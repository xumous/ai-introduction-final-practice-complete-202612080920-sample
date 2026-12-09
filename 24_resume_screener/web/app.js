// app.js —— “简历筛选与面试模拟官”前端单页应用（Vue 3 全局构建，零打包）。
//
// 结构：
// 1. 双语字典 T（英文默认，可一键切换中文）；
// 2. 内置 JD 与 6 份简历示例（离线演示，覆盖强/中/弱/转岗/应届/数据岗）；
// 3. Vue 应用：登录 / 简历筛选 / 面试模拟 / 历史 / 设置 / 管理端；
// 4. 所有请求通过 UI.request 发出，自动附带令牌并解包 {ok,data}。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navWorkspace: "Screening",                                                 // 分组
            navScreen: "Resume screening",                                             // 筛选页
            navInterview: "Interview room",                                            // 面试页
            navHistory: "History",                                                     // 历史
            navAdmin: "Administration",                                                // 管理
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",           // 管理子项
            navSettings: "Settings",                                                   // 设置
            screenTitle: "Screen a batch of resumes",                                  // 标题
            screenSub: "Paste the job description and up to six resumes. The assistant parses both sides, scores five dimensions and ranks the candidates.",  // 说明
            jdCard: "Job description",                                                 // JD 卡片
            jdLabel: "Paste the JD",                                                   // JD 标签
            jdPlaceholder: "Senior Frontend Engineer… 3+ years, React, TypeScript, Node.js, testing, Bachelor…",  // 占位
            loadSampleJd: "Load sample JD",                                            // 载入示例
            resumeCard: "Resumes",                                                     // 简历卡片
            resumeN: "Resume",                                                         // 简历
            candidateName: "Candidate name",                                            // 姓名
            resumeText: "Resume text",                                                  // 正文
            addResume: "Add resume",                                                    // 添加
            loadSamples: "Load 6 sample resumes",                                       // 载入示例
            remove: "Remove",                                                           // 删除
            screen: "Screen resumes",
            screening: "Screening…",                          // 按钮
            clearAll: "Clear all",                                                      // 清空
            needJd: "Paste a job description first.",                                   // 校验
            needResume: "Add at least one resume.",                                     // 校验
            maxSix: "At most six resumes per screening.",                               // 校验
            ranking: "Ranking",                                                         // 排行
            noRanking: "No screening yet",                                              // 空
            noRankingHint: "Load the sample JD and resumes, then press Screen resumes.",  // 空提示
            candidate: "Candidate",                                                     // 候选人
            total: "Total",
            rank: "Rank",
            recommendation: "Recommendation",             // 表头
            dims: "Dimensions",                                                         // 维度
            detail: "Detail",                                                          // 详情
            askQuestions: "Interview",                                                  // 面试
            exportCsv: "Export ranking (CSV)",                                          // 导出
            exportReport: "Export report (JSON)",                                       // 导出报告
            jdParsed: "Parsed from the JD",                                             // JD 解析结果
            requiredSkills: "Required skills",                                          // 必需技能
            yearsReq: "Years required",
            degreeReq: "Degree required",                    // 要求
            keywords: "JD keywords",                                                     // 关键词
            treeRules: "Decision-tree rules",                                            // 决策树规则
            treePath: "Why this label",                                                   // 判定路径
            treeCheck: "Decision-tree check",
            treeMatch: "matches the rubric",
            treeVaries: "varies from the rubric",  // 决策树校验
            weightsTitle: "Dimension weights",                                             // 权重
            profile: "Parsed profile",                                                    // 画像
            email: "Email",
            phone: "Phone",
            years: "Years",
            degree: "Degree",             // 字段
            skillsFound: "Skills found",                                                   // 技能
            projects: "Projects",                                                           // 项目
            matched: "Matched requirements",                                                // 命中
            missing: "Missing requirements",                                                // 缺失
            weakDims: "Weak dimensions",                                                    // 弱项
            highlights: "Strengths",                                                        // 亮点
            gaps: "Gaps",                                                                   // 短板
            cosine: "TF-IDF cosine",                                                        // 余弦
            interviewTitle: "Mock interview",                                                // 面试页
            interviewSub: "Eight questions generated from the gaps. Every answer is scored 1-5 against a rubric, with a follow-up probe.",  // 说明
            pickCandidate: "Pick a candidate first",                                          // 空
            pickCandidateHint: "Screen the resumes, then press Interview on a candidate row.",  // 空提示
            questionList: "Questions",                                                        // 题目列表
            technical: "Technical",
            behavioral: "Behavioural",                                // 类型
            questionNo: "Question",
            of: "of",                                                 // 进度
            answerPlaceholder: "Answer in 3-5 sentences: situation, action, result…",          // 占位
            sendAnswer: "Send answer",
            scoring: "Scoring…",                                    // 按钮
            score: "Score",
            rubric: "Rubric",
            coverage: "Coverage",
            length: "Length",           // 评分
            structure: "Structure",
            specificity: "Specificity",                                 // 评分项
            strengths: "What worked",
            improvements: "What to improve",
            followup: "Follow-up",   // 反馈
            nextQuestion: "Next question",
            finish: "Finish and score",                          // 按钮
            scorecard: "Scorecard",
            average: "Average",
            verdict: "Verdict",                     // 评分卡
            answered: "Answered",
            restart: "New interview",                                     // 状态
            historyTitle: "History",                                                            // 历史
            historySub: "Screenings and interview sessions stored locally for this account.",    // 说明
            screenings: "Screenings",
            interviews: "Interviews",                                  // 历史分类
            noHistory: "Nothing here yet.",                                                      // 空
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",       // 设置
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated.",  // 改密
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",  // 偏好
            feedback: "Feedback",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",  // 反馈
            methodTitle: "AI methods used",
            about: "About this build",                            // 关于
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",  // 用户
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "User",  // 字段
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",  // 操作
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",  // 审计
            exportAudit: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detailCol: "Detail",
            noAudit: "No events.",  // 审计表
            adminStats: "Analytics",
            adminStatsSub: "Usage, accounts and recent activity.",        // 统计
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",  // 统计卡
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",  // 登录
            authTitle: "Rank candidates, then interview them properly.",                             // 登录页
            authSub: "TF-IDF matches the resume to the JD, a rubric scores five dimensions, and the gaps become the interview script.",  // 说明
            authPoint1: "TF-IDF + cosine ranking",
            authPoint2: "Five-dimension rubric",
            authPoint3: "Decision tree with readable rules",  // 卖点
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",                  // 字段
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",   // 演示
            haveAccount: "Already have an account?",
            noAccount: "New here?",                          // 切换
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",  // 状态
            welcomeUser: "Signed in as",
            guestNote: "Sign in to keep your screening history",           // 顶栏
            saved: "Saved",
            deleted: "Deleted",
            strongYes: "Strong yes",
            yes: "Yes",
            maybe: "Maybe",
            no: "No",  // 结论
            skills: "skills",
            answers: "answers",                                                     // 短标签
            allCandidates: "All candidates",                                                          // 全部
            selected: "Selected",                                                                     // 选中
            close: "Close",
            preview: "Preview",                                                       // 通用
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWorkspace: "筛选",                                                       // 分组
            navScreen: "简历筛选",                                                       // 筛选
            navInterview: "面试间",                                                      // 面试
            navHistory: "历史记录",                                                      // 历史
            navAdmin: "管理",                                                            // 管理
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",               // 管理子项
            navSettings: "设置",                                                         // 设置
            screenTitle: "批量筛选简历",                                                  // 标题
            screenSub: "粘贴 JD 与最多 6 份简历，助手会同时解析双方、按五个维度打分并排序。",     // 说明
            jdCard: "职位描述（JD）",                                                     // JD
            jdLabel: "粘贴 JD",                                                          // 标签
            jdPlaceholder: "高级前端工程师…… 3 年以上，React、TypeScript、Node.js、自动化测试、本科及以上……",  // 占位
            loadSampleJd: "载入示例 JD",                                                  // 载入
            resumeCard: "简历",                                                          // 简历
            resumeN: "简历",                                                             // 简历
            candidateName: "候选人姓名",                                                  // 姓名
            resumeText: "简历正文",                                                       // 正文
            addResume: "添加简历",                                                        // 添加
            loadSamples: "载入 6 份示例简历",                                              // 载入
            remove: "移除",                                                              // 删除
            screen: "开始筛选",
            screening: "筛选中…",                                     // 按钮
            clearAll: "全部清空",                                                        // 清空
            needJd: "请先粘贴职位描述。",                                                  // 校验
            needResume: "至少添加一份简历。",                                              // 校验
            maxSix: "每批最多 6 份简历。",                                                 // 校验
            ranking: "排序结果",                                                          // 排行
            noRanking: "还没有筛选结果",                                                   // 空
            noRankingHint: "载入示例 JD 与简历，然后点“开始筛选”。",                          // 空提示
            candidate: "候选人",
            total: "总分",
            rank: "排名",
            recommendation: "结论",       // 表头
            dims: "维度",                                                                // 维度
            detail: "详情",                                                              // 详情
            askQuestions: "去面试",                                                       // 面试
            exportCsv: "导出排序（CSV）",                                                  // 导出
            exportReport: "导出报告（JSON）",                                              // 导出
            jdParsed: "从 JD 解析出的要求",                                                 // JD 解析
            requiredSkills: "必需技能",                                                    // 技能
            yearsReq: "年限要求",
            degreeReq: "学历要求",
            keywords: "JD 关键词",              // 要求
            treeRules: "决策树规则",                                                       // 决策树
            treePath: "判定路径",                                                          // 路径
            treeCheck: "决策树校验",
            treeMatch: "与量规一致",
            treeVaries: "与量规略有差异",     // 决策树校验
            weightsTitle: "维度权重",                                                      // 权重
            profile: "解析出的画像",                                                       // 画像
            email: "邮箱",
            phone: "电话",
            years: "工作年限",
            degree: "学历",                // 字段
            skillsFound: "识别到的技能",                                                    // 技能
            projects: "项目",                                                              // 项目
            matched: "已满足要求",                                                          // 命中
            missing: "缺失要求",                                                            // 缺失
            weakDims: "薄弱维度",                                                          // 弱项
            highlights: "亮点",                                                            // 亮点
            gaps: "短板",                                                                  // 短板
            cosine: "TF-IDF 余弦",                                                         // 余弦
            interviewTitle: "模拟面试",                                                     // 面试
            interviewSub: "根据能力缺口生成 8 道题；每个回答按量规打 1~5 分，并给出追问。",       // 说明
            pickCandidate: "还没有选择候选人",                                               // 空
            pickCandidateHint: "先在筛选页得到排序结果，再点某一行的“去面试”。",                  // 空提示
            questionList: "题目列表",                                                       // 列表
            technical: "技术题",
            behavioral: "行为题",                                       // 类型
            questionNo: "第",
            of: "题 / 共",                                                // 进度
            answerPlaceholder: "用 3~5 句话回答：情境、行动、结果……",                          // 占位
            sendAnswer: "提交回答",
            scoring: "评分中…",                                       // 按钮
            score: "得分",
            rubric: "评分量规",
            coverage: "要点覆盖",
            length: "篇幅",           // 评分
            structure: "结构",
            specificity: "具体性",                                        // 评分项
            strengths: "做得好的地方",
            improvements: "需要改进",
            followup: "追问",             // 反馈
            nextQuestion: "下一题",
            finish: "结束并生成评分卡",                                 // 按钮
            scorecard: "面试评分卡",
            average: "平均分",
            verdict: "结论",                        // 评分卡
            answered: "已答",
            restart: "重新面试",                                            // 状态
            historyTitle: "历史记录",                                                        // 历史
            historySub: "筛选与面试记录都保存在当前账号下（本地数据库）。",                        // 说明
            screenings: "筛选记录",
            interviews: "面试记录",                                   // 分类
            noHistory: "暂无记录。",                                                          // 空
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",                        // 设置
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新。",  // 改密
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",  // 偏好
            feedback: "体验反馈",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",  // 反馈
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",                                // 关于
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",  // 用户
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "普通用户",  // 字段
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",  // 操作
            userCreated: "用户已创建",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",  // 审计
            exportAudit: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detailCol: "详情",
            noAudit: "暂无事件。",  // 审计表
            adminStats: "数据统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",                // 统计
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",  // 统计卡
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",  // 登录
            authTitle: "先排出顺序，再认真地面试。",                                            // 标题
            authSub: "TF-IDF 把简历与 JD 匹配起来，量规给出五维分数，缺口直接变成面试脚本。",       // 说明
            authPoint1: "TF-IDF + 余弦排序",
            authPoint2: "五维评分量规",
            authPoint3: "可读规则输出的决策树",  // 卖点
            username: "用户名",
            password: "密码",
            pleaseWait: "请稍候…",                        // 字段
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 演示
            haveAccount: "已有账号？",
            noAccount: "第一次来？",                                  // 切换
            offline: "离线 · 本地计算",
            online: "在线",
            port: "端口",
            signOut: "退出",           // 状态
            welcomeUser: "当前登录",
            guestNote: "登录后可保存筛选历史",                            // 顶栏
            saved: "已保存",
            deleted: "已删除",
            strongYes: "强烈推荐",
            yes: "推荐",
            maybe: "待定",
            no: "不推荐",  // 结论
            skills: "项技能",
            answers: "题已回答",                                             // 短标签
            allCandidates: "全部候选人",                                                       // 全部
            selected: "已选中",                                                               // 选中
            close: "关闭",
            preview: "预览",                                                   // 通用
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 示例数据
    // 示例 JD：刻意包含技能、年限与学历要求，便于演示解析与打分
    const SAMPLE_JD = [
        "Senior Frontend Engineer — Hangzhou (full-time)",
        "We are building a data-heavy SaaS dashboard used by 200k operators every day.",
        "Responsibilities:",
        "- Own the web client end to end: React + TypeScript, state management, routing.",
        "- Work with the backend team on REST API design and Node.js BFF services.",
        "- Keep the bundle fast: performance tuning, lazy loading, Core Web Vitals.",
        "- Ship with automated testing (Jest, Playwright) and CI/CD pipelines.",
        "Requirements:",
        "- 3+ years of experience with JavaScript and TypeScript.",
        "- Deep knowledge of React and component design.",
        "- Experience with Node.js and API design.",
        "- Familiar with testing and CI/CD; Docker is a plus.",
        "- Bachelor degree or above, computer science preferred.",
        "- Bonus: data visualisation (ECharts), Kubernetes, cross-team communication.",
    ].join("\n");                                                                   // 用换行拼接成完整 JD

    // 六份示例简历：覆盖“强匹配 / 中匹配 / 转岗 / 应届 / 数据岗 / 弱匹配”
    const SAMPLE_RESUMES = [
        {
            name: "Chen Yu",                                                            // 姓名
            text: [
                "姓名：陈宇  (Chen Yu)",
                "邮箱：chenyu@example.com  电话：13800001111",
                "学历：硕士，计算机科学与技术，浙江大学，2019 年毕业",
                "工作年限：6 年",
                "技能：JavaScript, TypeScript, React, Vue, Node.js, REST API design, Jest, Playwright, CI/CD, Docker, performance tuning, ECharts",
                "工作经历：2019-2022 某电商公司 前端工程师；2022-2025 某 SaaS 公司 高级前端工程师",
                "项目：数据看板重构项目 —— 用 React + TypeScript 重写核心看板，首屏时间从 4.2s 降到 1.1s，转化率提升 12%。",
                "项目：组件库项目 —— 设计 40 个可复用组件，接入 Jest 单元测试，覆盖率 82%，被 5 个团队复用。",
                "项目：Node.js BFF 项目 —— 聚合 6 个后端接口，接口 P95 延迟从 800ms 降到 220ms。",
                "其他：主导跨团队沟通，推动 CI/CD 流水线落地，发布频率从每月 1 次提升到每周 2 次。",
            ].join("\n"),
        },
        {
            name: "Lin Xue",                                                             // 姓名
            text: [
                "姓名：林雪",
                "邮箱：linxue@example.com",
                "学历：本科，软件工程，杭州电子科技大学",
                "工作年限：3 年",
                "技能：JavaScript, TypeScript, React, HTML, CSS, Git, testing, REST API design",
                "项目：在线教育平台项目 —— 负责课程详情页与支付流程，使用 React + TypeScript，接入单元测试。",
                "项目：运营后台项目 —— 独立完成 12 个页面，配合后端完成接口联调。",
                "备注：了解 Node.js，正在学习 Docker 与性能优化。",
            ].join("\n"),
        },
        {
            name: "Zhao Kun",                                                            // 姓名
            text: [
                "姓名：赵坤",
                "邮箱：zhaokun@example.com",
                "学历：本科，信息管理",
                "工作年限：4 年",
                "技能：Java, Spring, MySQL, SQL, microservice, Docker, Linux, Git",
                "项目：订单中心项目 —— 使用 Java + Spring 开发微服务，QPS 从 2000 提升到 6000。",
                "项目：权限系统项目 —— 设计 RBAC 模型，接入 30 个内部系统。",
                "备注：希望转前端方向，自学过 HTML 与 CSS，尚未在生产项目中使用 React。",
            ].join("\n"),
        },
        {
            name: "Sun Qi",                                                              // 姓名
            text: [
                "姓名：孙琪",
                "邮箱：sunqi@example.com",
                "学历：本科，计算机科学与技术，2025 届应届毕业生",
                "工作年限：0 年",
                "技能：JavaScript, HTML, CSS, React, Git, Python",
                "项目：校园二手交易平台项目 —— 使用 React + Node.js 完成课程设计，实现商品发布与聊天功能。",
                "项目：毕业设计项目 —— 基于 React 的可视化图表库，使用 ECharts 渲染 10 类图表。",
                "实习：某创业公司前端实习 3 个月，修复 20 个 UI 缺陷。",
            ].join("\n"),
        },
        {
            name: "Wu Tong",                                                             // 姓名
            text: [
                "姓名：吴桐",
                "邮箱：wutong@example.com",
                "学历：硕士，统计学",
                "工作年限：5 年",
                "技能：Python, SQL, data analysis, statistics, visualization, machine learning, Tableau, Excel",
                "项目：用户增长分析项目 —— 用 Python + SQL 搭建指标看板，A/B 测试使留存提升 8%。",
                "项目：推荐系统项目 —— 使用机器学习模型做召回，CTR 提升 6%。",
                "备注：不熟悉 React 与 TypeScript，主要与前端团队协作完成可视化嵌入。",
            ].join("\n"),
        },
        {
            name: "He Miao",                                                             // 姓名
            text: [
                "姓名：何苗",
                "邮箱：hemiao@example.com",
                "学历：大专，市场营销",
                "工作年限：2 年",
                "技能：沟通协作, Excel, 产品思维, agile",
                "项目：活动运营项目 —— 负责活动页面文案与排期，配合外包团队上线。",
                "项目：客户回访项目 —— 整理 400 条反馈，输出需求文档。",
                "备注：没有编程经验。",
            ].join("\n"),
        },
    ];                                                                               // 示例简历结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                          // 创建应用
        setup() {                                                                      // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Resume Screener & Interviewer",
                name_zh: "简历筛选与面试模拟官",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17854,
                version: "1.0.0",
                accent: "#2563eb",
                accent2: "#f59e0b"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                           // 语言
            const theme = ref(UI.getTheme());                                             // 主题
            const user = ref(null);                                                       // 用户
            const page = ref("screen");                                                   // 当前页面
            const authMode = ref("login");                                                // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""});   // 认证表单
            const authBusy = ref(false);                                                  // 认证中

            // ---------------- 筛选状态
            const jd = ref("");                                                           // JD 文本
            const resumes = ref([{name: "", text: ""}]);                                // 简历列表（至少一行）
            const result = ref(null);                                                     // 筛选结果
            const busy = ref(false);                                                      // 筛选中
            const formError = ref("");                                                    // 校验错误
            const selectedId = ref("");                                                   // 当前查看的候选人 id
            const dimChart = ref("");                                                     // 维度柱状图 SVG

            // ---------------- 面试状态
            const session = reactive({                                                    // 面试会话
                name: "",                                                                   // 候选人
                jd: "",                                                                     // JD
                resume: "",                                                                 // 简历正文
                questions: [],                                                              // 题目
                index: 0,                                                                   // 当前题号
                messages: [],                                                               // 聊天消息
                records: [],                                                                // 逐题得分
                card: null,                                                                 // 评分卡
                started: false,                                                             // 是否已开始
                done: false,                                                                // 是否结束
                busy: false,                                                                // 评分中
            });
            const answerText = ref("");                                                    // 回答输入框
            const chatBox = ref(null);                                                     // 聊天容器

            // ---------------- 历史 / 设置 / 管理
            const history = ref({screenings: [], interviews: []});                        // 历史
            const users = ref([]);                                                          // 用户
            const userStats = ref({});                                                      // 用户统计
            const audit = ref([]);                                                          // 审计
            const stats = ref(null);                                                        // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});                // 改密
            const feedback = reactive({rating: 5, comment: ""});                           // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                     // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;             // 回退英文
            };
            const localText = function (en, zh) {                                          // 二选一
                return lang.value === "zh" ? zh : en;                                         // 按语言
            };
            const isAdmin = computed(function () {                                         // 管理员
                return !!user.value && user.value.role === "admin";                           // 布尔
            });
            const pageTitle = computed(function () {                                       // 顶栏标题
                const map = {
                    screen: "screenTitle",
                    interview: "interviewTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "screenTitle");                                   // 取翻译
            });
            const navGroups = computed(function () {                                       // 侧边导航
                const groups = [{
                    label: t("navWorkspace"), items: [
                        {id: "screen", icon: "◫", key: "navScreen"},                             // 筛选
                        {id: "interview", icon: "✦", key: "navInterview"},                       // 面试
                        {id: "history", icon: "◷", key: "navHistory"},                           // 历史
                    ]
                }];
                if (isAdmin.value) {                                                          // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                             // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                             // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                             // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                               // 返回
            });
            const ranking = computed(function () {                                         // 排序表
                return result.value ? result.value.candidates : [];                           // 无结果返回空数组
            });
            const selected = computed(function () {                                        // 当前候选人
                if (!result.value) {
                    return null;
                }                                           // 无结果
                return result.value.candidates.find(function (c) {
                    return c.id === selectedId.value;
                }) || null;  // 查找
            });
            const currentQuestion = computed(function () {                                 // 当前面试题
                return session.questions[session.index] || null;                              // 可能为空
            });
            const progressPct = computed(function () {                                     // 面试进度
                if (!session.questions.length) {
                    return 0;
                }                                  // 无题目
                return Math.round((session.records.length / session.questions.length) * 100);  // 已答比例
            });

            // ---------------- 通用方法
            function toggleLang() {                                                        // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                              // 取反
                UI.setLang(lang.value);                                                      // 记住
                document.documentElement.setAttribute("lang", lang.value);                    // 更新 lang
            }

            function toggleTheme() {                                                       // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                       // 取反
                UI.setTheme(theme.value);                                                     // 应用
            }

            function go(target) {                                                          // 切页
                page.value = target;                                                         // 设置
                if (target === "history") {
                    loadHistory();
                }                                  // 历史
                if (target === "users") {
                    loadUsers();
                }                                      // 用户
                if (target === "audit") {
                    loadAudit();
                }                                      // 审计
                if (target === "stats") {
                    loadStats();
                }                                      // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                              // 回顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                          // 头像
            function dimName(id) {                                                         // 维度显示名
                const names = {
                    skills: ["skills", "技能匹配"],
                    experience: ["experience", "经验年限"],
                    education: ["education", "学历"],
                    projects: ["projects", "项目厚度"],
                    semantic: ["semantic", "语义相似"]
                };  // 映射
                const pair = names[id] || [id, id];                                          // 默认
                return lang.value === "zh" ? pair[1] : pair[0];                               // 按语言
            }

            function recKey(label) {                                                       // 结论翻译键
                const map = {strong_yes: "strongYes", yes: "yes", maybe: "maybe", no: "no"}; // 映射
                return t(map[label] || "maybe");                                             // 返回文案
            }

            function recClass(label) {                                                     // 结论颜色
                if (label === "strong_yes" || label === "yes") {
                    return "ok";
                }               // 通过类
                if (label === "maybe") {
                    return "warn";
                }                                     // 待定
                return "danger";                                                             // 不推荐
            }

            function skillText(list) {                                                     // 技能列表转文字
                return (list || []).map(function (s) {
                    return localText(s.en, s.zh);
                }).join(" · ");  // 连接
            }

            function lines(text) {                                                         // 按行拆分
                return String(text || "").split("\n");                                        // 返回数组
            }

            function scrollChat() {                                                        // 聊天滚到底
                nextTick(function () {                                                       // 等 DOM
                    if (chatBox.value) {
                        chatBox.value.scrollTop = chatBox.value.scrollHeight;
                    }  // 设置滚动
                });
            }

            // ---------------- 认证
            async function submitAuth() {                                                   // 登录 / 注册
                if (!authForm.username.trim() || !authForm.password) {                        // 校验
                    UI.toast(t("username") + " / " + t("password"), "warn");                    // 提示
                    return;                                                                    // 结束
                }
                authBusy.value = true;                                                       // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                      // 登录体
                        ? {username: authForm.username, password: authForm.password}             // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                      // 请求
                    UI.setToken(data.token);                                                     // 保存令牌
                    await afterLogin(data.user);                                                 // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                            // 提示
                } catch (e) {                                                                  // 失败
                    UI.toast(e.message, "error");                                                // 提示
                } finally {
                    authBusy.value = false;
                }                                          // 收尾
            }

            async function afterLogin(userData) {                                           // 登录后
                user.value = userData;                                                        // 保存用户
                page.value = "screen";                                                        // 回筛选页
                await loadHistory();                                                          // 载入历史
            }

            async function logout() {                                                       // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                              // 清令牌
                user.value = null;                                                            // 清用户
                result.value = null;                                                          // 清结果
                session.started = false;                                                      // 清面试
                page.value = "screen";                                                        // 回首页
            }

            function handleUnauthorized() {                                                  // 401
                user.value = null;                                                             // 回登录
                UI.toast(t("pleaseWait"), "warn");                                              // 提示
            }

            // ---------------- 筛选
            function loadSampleJd() {                                                        // 载入示例 JD
                jd.value = SAMPLE_JD;                                                          // 填充
            }

            function loadSampleResumes() {                                                   // 载入 6 份示例简历
                resumes.value = SAMPLE_RESUMES.map(function (r) {
                    return {name: r.name, text: r.text};
                });  // 深拷贝
                UI.toast(t("saved"), "ok");                                                    // 提示
            }

            function addResume() {                                                           // 添加一份空简历
                if (resumes.value.length >= 6) {                                               // 上限
                    UI.toast(t("maxSix"), "warn");                                               // 提示
                    return;                                                                      // 结束
                }
                resumes.value.push({name: "", text: ""});                                     // 追加
            }

            function removeResume(index) {                                                   // 移除
                resumes.value.splice(index, 1);                                                // 删除
                if (!resumes.value.length) {
                    resumes.value.push({name: "", text: ""});
                }       // 至少保留一行
            }

            function clearAll() {                                                            // 清空
                jd.value = "";                                                                 // 清 JD
                resumes.value = [{name: "", text: ""}];                                       // 重置简历
                result.value = null;                                                           // 清结果
                selectedId.value = "";                                                         // 清选择
                dimChart.value = "";                                                           // 清图表
                formError.value = "";                                                          // 清错误
            }

            function pickCandidate(candidate) {                                              // 查看候选人详情
                selectedId.value = candidate.id;                                               // 记录
                const items = result.value.dimensions.map(function (d) {                        // 五维数据
                    return {label: dimName(d.id), value: Math.round(candidate.scores[d.id] * 100)};  // 转百分比
                });
                dimChart.value = UI.barChart(items, {width: 520, height: 190});                // 画图
            }

            function recommendationBars() {                                                   // 结论分布图
                if (!result.value) {
                    return "";
                }                                               // 无结果
                const counts = {strong_yes: 0, yes: 0, maybe: 0, no: 0};                       // 计数
                result.value.candidates.forEach(function (c) {
                    counts[c.recommendation] += 1;
                });  // 累加
                const items = ["strong_yes", "yes", "maybe", "no"].map(function (k) {            // 转图表数据
                    return {label: recKey(k), value: counts[k]};                                 // 名称与数量
                });
                return UI.barChart(items, {width: 460, height: 180});                          // 返回 SVG
            }

            function treePathText(candidate) {                                                 // 判定路径文字
                return (candidate.tree_path || []).map(function (c) {                            // 逐条
                    return dimName(c.dim) + " " + c.op + " " + c.value;                            // 拼成条件
                }).join(lang.value === "zh" ? " 且 " : " AND ");                                 // 连接
            }

            async function runScreen() {                                                       // 执行筛选
                formError.value = "";                                                            // 清错误
                if (!jd.value.trim()) {
                    formError.value = t("needJd");
                    return;
                }                  // 校验 JD
                const filled = resumes.value.filter(function (r) {
                    return r.text.trim().length > 20;
                });  // 过滤空简历
                if (!filled.length) {
                    formError.value = t("needResume");
                    return;
                }                // 校验简历
                if (filled.length > 6) {
                    formError.value = t("maxSix");
                    return;
                }                 // 校验数量
                busy.value = true;                                                               // 忙碌
                try {
                    const data = await UI.post("/api/engine/screen", {jd: jd.value, resumes: filled});  // 请求
                    result.value = data;                                                           // 保存结果
                    selectedId.value = data.candidates.length ? data.candidates[0].id : "";         // 默认选第一名
                    if (data.candidates.length) {
                        pickCandidate(data.candidates[0]);
                    }              // 画维度图
                    UI.toast(t("saved"), "ok");                                                     // 提示
                } catch (e) {                                                                     // 失败
                    UI.toast(e.message, "error");                                                   // 提示
                } finally {
                    busy.value = false;
                }                                                  // 收尾
            }

            function exportRankingCsv() {                                                       // 导出排序 CSV
                if (!result.value) {
                    return;
                }                                                    // 无结果
                const header = ["rank", "name", "total", "skills", "experience", "education", "projects", "semantic", "recommendation"];  // 表头
                const rows = result.value.candidates.map(function (c) {                            // 逐行
                    return [c.rank, c.name, c.scores.total, c.scores.skills, c.scores.experience, c.scores.education, c.scores.projects, c.scores.semantic, c.recommendation].join(",");  // 用逗号连接
                });
                UI.download("screening-ranking.csv", header.join(",") + "\n" + rows.join("\n"), "text/csv");  // 下载
            }

            function exportReport() {                                                           // 导出完整报告
                if (!result.value) {
                    return;
                }                                                    // 无结果
                UI.download("screening-report.json", JSON.stringify({
                    screening: result.value,
                    interview: session.card
                }, null, 2), "application/json");  // 下载
            }

            // ---------------- 面试
            async function startInterview(candidate) {                                          // 从候选人开始面试
                if (!result.value) {
                    return;
                }                                                    // 无结果
                session.name = candidate.name;                                                    // 候选人
                session.jd = jd.value;                                                            // JD
                const source = resumes.value.find(function (r) {
                    return r.name === candidate.name;
                });  // 找到原始简历
                session.resume = source ? source.text : "";                                        // 简历正文
                session.busy = true;                                                              // 忙碌
                try {
                    const data = await UI.post("/api/engine/questions", {
                        jd: jd.value,
                        resume_text: session.resume,
                        name: candidate.name
                    });  // 生成题目
                    session.questions = data.questions;                                              // 保存
                    session.index = 0;                                                               // 重置
                    session.records = [];                                                            // 清得分
                    session.card = null;                                                             // 清评分卡
                    session.done = false;                                                            // 未结束
                    session.started = true;                                                          // 已开始
                    const start = await UI.post("/api/engine/interview", {
                        action: "start",
                        name: candidate.name,
                        questions: data.questions,
                        lang: lang.value
                    });  // 开场
                    session.messages = [{role: "assistant", text: localText(start.message_en, start.message_zh)}];  // 开场白
                    page.value = "interview";                                                         // 切页
                    scrollChat();                                                                     // 滚动
                } catch (e) {                                                                       // 失败
                    UI.toast(e.message, "error");                                                     // 提示
                } finally {
                    session.busy = false;
                }                                                  // 收尾
            }

            async function submitAnswer() {                                                       // 提交回答
                const text = answerText.value.trim();                                              // 取文本
                if (!text || !currentQuestion.value || session.busy) {
                    return;
                }                    // 校验
                if (text.length < 8) {
                    UI.toast(t("answerPlaceholder"), "warn");
                    return;
                }           // 太短
                session.messages.push({role: "user", text: text});                                // 加入用户消息
                answerText.value = "";                                                              // 清输入
                session.busy = true;                                                                // 忙碌
                scrollChat();                                                                       // 滚动
                try {
                    const data = await UI.post("/api/engine/interview", {                              // 请求评分
                        action: "answer",                                                                // 动作
                        question: currentQuestion.value,                                                 // 当前题
                        answer: text,                                                                    // 回答
                        lang: lang.value,                                                                 // 语言
                    });
                    session.messages.push({                                                            // 加入反馈消息
                        role: "assistant",
                        text: localText(data.strengths_en.join(" "), data.strengths_zh.join(" ")) + "\n" +
                            localText(data.improvements_en.join(" "), data.improvements_zh.join(" ")) + "\n" +
                            localText(t("followup") + ": " + data.followup_en, t("followup") + "：" + data.followup_zh),
                        score: data.score,                                                               // 分数
                        rubric: data.rubric,                                                             // 量规
                    });
                    session.records.push({                                                             // 记录
                        id: currentQuestion.value.id,                                                    // 题目 id
                        type: currentQuestion.value.type,                                                // 类型
                        score: data.score,                                                               // 分数
                        question: localText(currentQuestion.value.en, currentQuestion.value.zh),         // 题目文本
                    });
                    scrollChat();                                                                      // 滚动
                } catch (e) {                                                                        // 失败
                    UI.toast(e.message, "error");                                                      // 提示
                } finally {
                    session.busy = false;
                }                                                   // 收尾
            }

            function nextQuestion() {                                                              // 下一题
                if (session.index + 1 >= session.questions.length) {                                  // 已是最后一题
                    finishInterview();                                                                  // 直接结束
                    return;                                                                            // 结束
                }
                session.index += 1;                                                                  // 前进一题
                const q = currentQuestion.value;                                                      // 取题目
                session.messages.push({role: "assistant", text: localText(q.en, q.zh)});             // 提问消息
                scrollChat();                                                                         // 滚动
            }

            async function finishInterview() {                                                      // 结束并生成评分卡
                if (!session.records.length) {
                    UI.toast(t("pickCandidate"), "warn");
                    return;
                }        // 至少一题
                session.busy = true;                                                                  // 忙碌
                try {
                    const card = await UI.post("/api/engine/interview", {                                // 请求汇总
                        action: "summary",                                                                 // 动作
                        name: session.name,                                                                // 候选人
                        records: session.records,                                                           // 逐题得分
                    });
                    session.card = card;                                                                 // 保存评分卡
                    session.done = true;                                                                 // 标记结束
                    UI.toast(t("scorecard"), "ok");                                                      // 提示
                } catch (e) {                                                                          // 失败
                    UI.toast(e.message, "error");                                                        // 提示
                } finally {
                    session.busy = false;
                }                                                     // 收尾
            }

            function restartInterview() {                                                            // 重新面试
                session.messages = [];                                                                 // 清消息
                session.records = [];                                                                  // 清得分
                session.card = null;                                                                   // 清评分卡
                session.index = 0;                                                                     // 回第一题
                session.done = false;                                                                  // 未结束
                const q = currentQuestion.value;                                                       // 第一题
                if (q) {
                    session.messages.push({role: "assistant", text: localText(q.en, q.zh)});
                }   // 重新提问
            }

            function scorecardBars() {                                                               // 评分卡柱状图
                if (!session.card || !session.card.count) {
                    return "";
                }                               // 无数据
                const items = session.records.map(function (r, i) {                                    // 每题一根柱
                    return {label: t("questionNo") + (i + 1), value: r.score};                          // 名称与分数
                });
                return UI.barChart(items, {width: 620, height: 210});                                 // 画图
            }

            // ---------------- 历史
            async function loadHistory() {                                                           // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                                    // 请求
                    history.value = {screenings: data.screenings || [], interviews: data.interviews || []};  // 保存
                } catch (e) { /* 游客静默 */
                }
            }

            async function deleteRecord(kind, item) {                                                // 删除历史
                const ok = await UI.confirm(t("remove"), localText(item.summary_en || item.verdict_en, item.summary_zh || item.verdict_zh));  // 确认
                if (!ok) {
                    return;
                }                                                                    // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                              // 删除
                    if (kind === "screening") {
                        history.value.screenings = history.value.screenings.filter(function (x) {
                            return x.id !== item.id;
                        });
                    }  // 本地移除
                    else {
                        history.value.interviews = history.value.interviews.filter(function (x) {
                            return x.id !== item.id;
                        });
                    }  // 本地移除
                    UI.toast(t("deleted"), "ok");                                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                            // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                                          // 修改密码
                if (pwdForm.new_password.length < 6) {
                    UI.toast(t("newPassword"), "warn");
                    return;
                }      // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                             // 请求
                    UI.setToken(data.token);                                                               // 更新令牌
                    pwdForm.old_password = "";                                                             // 清表单
                    pwdForm.new_password = "";                                                             // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                   // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                             // 错误
            }

            async function submitFeedback() {                                                           // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});   // 请求
                    feedback.comment = "";                                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                              // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                               // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                          // 请求
                    users.value = data.users;                                                               // 用户
                    userStats.value = data.stats;                                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                              // 错误
            }

            async function createUser() {                                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};            // 暂存
                const id = await UI.modal({
                    title: t("createUser"),                                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                                 // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {          // 确认
                                payload.username = box.querySelector("#cu-name").value;                              // 用户名
                                payload.password = box.querySelector("#cu-pass").value;                              // 密码
                                payload.display_name = box.querySelector("#cu-display").value;                        // 显示名
                                payload.role = box.querySelector("#cu-role").value;                                  // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                               // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                              // 请求
                    UI.toast(t("userCreated"), "ok");                                                        // 提示
                    await loadUsers();                                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                              // 错误
            }

            async function toggleActive(account) {                                                       // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + account.id, {active: !account.active});            // 请求
                    await loadUsers();                                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                               // 错误
            }

            async function resetUserPassword(account) {                                                  // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                         // 输入
                if (!value) {
                    return;
                }                                                                     // 取消
                try {
                    await UI.post("/api/admin/users/" + account.id + "/reset", {password: value});           // 请求
                    UI.toast(t("saved"), "ok");                                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                               // 错误
            }

            async function deleteUser(account) {                                                          // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                           // 确认
                if (!ok) {
                    return;
                }                                                                        // 取消
                try {
                    await UI.del("/api/admin/users/" + account.id);                                            // 请求
                    await loadUsers();                                                                         // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                // 错误
            }

            async function loadAudit() {                                                                   // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                             // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                   // 错误
            }

            async function exportAudit() {                                                                 // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                                             // 二进制
                    const url = URL.createObjectURL(blob);                                                      // 临时地址
                    const a = document.createElement("a");                                                      // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                                           // 触发下载
                    URL.revokeObjectURL(url);                                                                   // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                  // 错误
            }

            async function loadStats() {                                                                    // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                        // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
            }

            function actionBars() {                                                                          // 动作分布
                if (!stats.value) {
                    return "";
                }                                                               // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                                         // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                                     // 挂载
                UI.onUnauthorized = handleUnauthorized;                                                         // 401 回调
                UI.setTheme(theme.value);                                                                       // 主题
                document.documentElement.setAttribute("lang", lang.value);                                       // 语言
                try {
                    const m = await UI.get("/api/meta");                                                          // 元信息
                    meta.value = m;                                                                               // 保存
                    document.title = localText(m.name_en, m.name_zh);                                              // 标题
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent", m.accent);
                    }             // 主色
                    if (m.accent2) {
                        document.documentElement.style.setProperty("--accent-2", m.accent2);
                    }          // 辅色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                            // 已有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                    // 校验
                        await afterLogin(me.user);                                                                  // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                                              // 清掉
                }
            });

            function hexToSoft(hex) {                                                                          // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                                   // 匹配
                if (!m) {
                    return "rgba(37,99,235,0.14)";
                }                                                        // 默认蓝
                const n = parseInt(m[1], 16);                                                                     // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                                       // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                                                // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,                              // 基础
                jd, resumes, result, busy, formError, selectedId, dimChart, ranking, selected,                   // 筛选
                session, answerText, chatBox, currentQuestion, progressPct,                                      // 面试
                history, users, userStats, audit, stats, pwdForm, feedback,                                      // 历史 / 管理
                isAdmin, pageTitle, navGroups,                                                                   // 计算属性
                toggleLang, toggleTheme, go, initials, localText, dimName, recKey, recClass,                      // 工具
                skillText, lines, scrollChat,                                                                    // 工具
                submitAuth, logout,                                                                              // 认证
                loadSampleJd, loadSampleResumes, addResume, removeResume, clearAll,                              // 筛选操作
                pickCandidate, recommendationBars, treePathText, runScreen, exportRankingCsv, exportReport,       // 筛选操作
                startInterview, submitAnswer, nextQuestion, finishInterview, restartInterview, scorecardBars,     // 面试操作
                loadHistory, deleteRecord,                                                                       // 历史
                updatePassword, submitFeedback,                                                                   // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                               // 用户
                loadAudit, exportAudit, loadStats, actionBars,                                                    // 审计 / 统计
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RS</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 24</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('screenSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('weightsTitle') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('interviewSub') }}</span></div></div>
      </div>
      <div class="tag-list mt-24">
        <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ lang === 'zh' ? m.zh : m.en }}</span>
      </div>
    </div>
    <div class="small faint">{{ meta.name_en }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
  </div>
  <div class="auth-form">
    <div class="auth-box">
      <div class="between">
        <div class="seg">
          <button :class="{ on: authMode === 'login' }" @click="authMode = 'login'">{{ t('signIn') }}</button>
          <button :class="{ on: authMode === 'register' }" @click="authMode = 'register'">{{ t('signUp') }}</button>
        </div>
        <button class="icon-btn" @click="toggleLang">{{ lang === 'en' ? '中' : 'EN' }}</button>
      </div>
      <h2 class="mt-16">{{ authMode === 'login' ? t('welcomeBack') : t('createAccount') }}</h2>
      <p class="sub">{{ authMode === 'login' ? t('authSub') : t('guestNote') }}</p>
      <form @submit.prevent="submitAuth">
        <div class="field" v-if="authMode === 'register'">
          <label class="label">{{ t('displayName') }}</label>
          <input class="input" v-model="authForm.display_name" autocomplete="name" />
        </div>
        <div class="field">
          <label class="label">{{ t('username') }}</label>
          <input class="input" v-model="authForm.username" autocomplete="username" required />
        </div>
        <div class="field">
          <label class="label">{{ t('password') }}</label>
          <input class="input" type="password" v-model="authForm.password" autocomplete="current-password" required />
        </div>
        <button class="btn primary block" type="submit" :disabled="authBusy">{{ authBusy ? t('pleaseWait') : (authMode === 'login' ? t('signIn') : t('signUp')) }}</button>
      </form>
      <div class="auth-demo">
        <div class="bold small">{{ t('demoAccounts') }}</div>
        <div class="mono">{{ t('demoHint') }}</div>
      </div>
      <div class="auth-switch">
        {{ authMode === 'login' ? t('noAccount') : t('haveAccount') }}
        <a href="#" @click.prevent="authMode = authMode === 'login' ? 'register' : 'login'">{{ authMode === 'login' ? t('signUp') : t('signIn') }}</a>
      </div>
    </div>
  </div>
</div>

<div class="shell" v-else>
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-mark">RS</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 24 · Recruiting</div>
      </div>
    </div>
    <div class="nav-group" v-for="group in navGroups" :key="group.label">
      <div class="nav-label">{{ group.label }}</div>
      <div class="nav-item" v-for="item in group.items" :key="item.id" :class="{ active: page === item.id }" @click="go(item.id)">
        <span class="ico">{{ item.icon }}</span><span>{{ t(item.key) }}</span>
      </div>
    </div>
    <div class="nav-spacer"></div>
    <div class="sidebar-foot">
      <div class="row">
        <div class="user-avatar">{{ initials(user.display_name) }}</div>
        <div style="min-width:0">
          <div class="small bold" style="overflow:hidden;text-overflow:ellipsis">{{ user.display_name }}</div>
          <div class="tiny faint">{{ user.role === 'admin' ? t('adminRole') : t('userRole') }}</div>
        </div>
      </div>
      <div class="row mt-8">
        <button class="btn sm ghost" @click="toggleLang">{{ lang === 'en' ? '中文' : 'EN' }}</button>
        <button class="btn sm ghost" @click="toggleTheme">{{ theme === 'dark' ? '☀' : '☾' }}</button>
        <button class="btn sm ghost" @click="logout">{{ t('signOut') }}</button>
      </div>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <div>
        <h1>{{ pageTitle }}</h1>
        <div class="sub">{{ localText(meta.tagline_en, meta.tagline_zh) }}</div>
      </div>
      <div class="topbar-spacer"></div>
      <span class="chip accent"><span class="dot"></span>{{ t('online') }}</span>
      <span class="chip">{{ t('port') }} {{ meta.port }}</span>
      <span class="chip">{{ t('welcomeUser') }} {{ user.username }}</span>
    </header>

    <main class="content">
      <!-- ================= 简历筛选 ================= -->
      <section v-if="page === 'screen'" class="fade-in">
        <div class="page-head"><h2>{{ t('screenTitle') }}</h2><p>{{ t('screenSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('jdCard') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="loadSampleJd">{{ t('loadSampleJd') }}</button>
            </div>
            <div class="field">
              <label class="label">{{ t('jdLabel') }}</label>
              <textarea class="textarea" v-model="jd" :placeholder="t('jdPlaceholder')"></textarea>
              <div class="editor-foot"><span>{{ jd.length }} chars</span></div>
            </div>
            <div class="card-head mt-8">
              <div class="card-title">{{ t('resumeCard') }} ({{ resumes.length }}/6)</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="loadSampleResumes">{{ t('loadSamples') }}</button>
            </div>
            <div class="resume-row" v-for="(r, i) in resumes" :key="i">
              <div class="between">
                <span class="chip">{{ t('resumeN') }} {{ i + 1 }}</span>
                <button class="btn sm ghost" @click="removeResume(i)">{{ t('remove') }}</button>
              </div>
              <input class="input mt-8" v-model="r.name" :placeholder="t('candidateName')" />
              <textarea class="textarea mt-8" v-model="r.text" :placeholder="t('resumeText')"></textarea>
              <div class="editor-foot"><span>{{ r.text.length }} chars</span></div>
            </div>
            <div class="row wrap mt-8">
              <button class="btn ghost" @click="addResume" :disabled="resumes.length >= 6">+ {{ t('addResume') }}</button>
              <button class="btn primary" @click="runScreen" :disabled="busy">{{ busy ? t('screening') : t('screen') }}</button>
              <button class="btn ghost" @click="clearAll">{{ t('clearAll') }}</button>
            </div>
            <div class="field-error" v-if="formError">{{ formError }}</div>
          </div>

          <div class="col" style="gap:16px">
            <div class="card">
              <div class="empty" v-if="!result">
                <div class="big">◫</div>
                <div class="bold">{{ t('noRanking') }}</div>
                <div class="small">{{ t('noRankingHint') }}</div>
              </div>
              <template v-else>
                <div class="card-head">
                  <div class="card-title">{{ t('ranking') }}</div>
                  <div class="spacer"></div>
                  <button class="btn sm ghost" @click="exportRankingCsv">{{ t('exportCsv') }}</button>
                  <button class="btn sm ghost" @click="exportReport">{{ t('exportReport') }}</button>
                </div>
                <table class="table">
                  <thead><tr><th>#</th><th>{{ t('candidate') }}</th><th>{{ t('total') }}</th><th>{{ t('dims') }}</th><th>{{ t('recommendation') }}</th><th></th></tr></thead>
                  <tbody>
                    <tr v-for="c in ranking" :key="c.id" :class="{ 'row-on': selectedId === c.id }">
                      <td class="mono">{{ c.rank }}</td>
                      <td>
                        <div class="bold">{{ c.name }}</div>
                        <div class="tiny faint">{{ c.years }}y · {{ localText(c.degree_en, c.degree_zh) || '-' }} · {{ c.skills.length }} {{ t('skills') }}</div>
                      </td>
                      <td><b class="total-score">{{ c.scores.total }}</b></td>
                      <td style="min-width:130px">
                        <div class="mini-bars">
                          <i v-for="d in result.dimensions" :key="d.id" :style="{ height: Math.max(3, c.scores[d.id] * 26) + 'px' }" :title="dimName(d.id) + ': ' + Math.round(c.scores[d.id] * 100) + '%'"></i>
                        </div>
                      </td>
                      <td><span class="chip" :class="recClass(c.recommendation)">{{ recKey(c.recommendation) }}</span></td>
                      <td class="right">
                        <div class="actions">
                          <button class="btn sm ghost" @click="pickCandidate(c)">{{ t('detail') }}</button>
                          <button class="btn sm" @click="startInterview(c)">{{ t('askQuestions') }}</button>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
                <div class="tiny faint mt-8">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</div>
              </template>
            </div>

            <div class="card" v-if="result">
              <div class="card-title mb-8">{{ t('jdParsed') }}</div>
              <div class="row wrap mb-8">
                <span class="chip accent" v-for="s in result.jd.skills" :key="s.id">{{ lang === 'zh' ? s.zh : s.en }} ×{{ s.weight }}</span>
              </div>
              <div class="row wrap small faint">
                <span class="chip">{{ t('yearsReq') }}: {{ result.jd.years_req }}</span>
                <span class="chip">{{ t('degreeReq') }}: {{ lang === 'zh' ? result.jd.degree_req_zh : result.jd.degree_req_en }}</span>
                <span class="chip" v-for="(k, i) in result.jd.keywords.slice(0, 6)" :key="i">{{ k }}</span>
              </div>
              <div class="divider"></div>
              <div class="between">
                <div class="card-title">{{ t('treeRules') }}</div>
                <span class="tiny faint">{{ t('weightsTitle') }}: 0.35 / 0.22 / 0.13 / 0.15 / 0.15</span>
              </div>
              <div class="rule mono" v-for="(r, i) in result.tree_rules.slice(0, 5)" :key="i">{{ r }}</div>
            </div>
          </div>
        </div>

        <!-- 候选人详情 -->
        <div class="card mt-16" v-if="selected">
          <div class="card-head">
            <div class="card-title">{{ t('profile') }} · {{ selected.name }}</div>
            <div class="spacer"></div>
            <span class="chip" :class="recClass(selected.recommendation)">{{ recKey(selected.recommendation) }}</span>
            <button class="btn sm ghost" @click="startInterview(selected)">{{ t('askQuestions') }}</button>
          </div>
          <div class="grid cols-2">
            <div>
              <div class="kv mb-16">
                <dt>{{ t('email') }}</dt><dd class="mono">{{ selected.email || '-' }}</dd>
                <dt>{{ t('phone') }}</dt><dd class="mono">{{ selected.phone || '-' }}</dd>
                <dt>{{ t('years') }}</dt><dd>{{ selected.years }}</dd>
                <dt>{{ t('degree') }}</dt><dd>{{ localText(selected.degree_en, selected.degree_zh) || '-' }}</dd>
                <dt>{{ t('cosine') }}</dt><dd class="mono">{{ selected.cosine }}</dd>
                <dt>{{ t('total') }}</dt><dd><b>{{ selected.scores.total }}</b></dd>
              </div>
              <div class="card-title mb-8">{{ t('dims') }}</div>
              <div v-html="dimChart"></div>
              <div class="tiny faint mt-8" v-if="selected.tree_path.length">{{ t('treePath') }}: {{ treePathText(selected) }}</div>
              <div class="tiny faint mt-8" v-if="selected.tree_path.length">
                {{ t('treeCheck') }}: <b>{{ recKey(selected.tree_recommendation) }}</b>
                <span :class="selected.tree_agrees ? 'ok-text' : 'warn-text'">{{ selected.tree_agrees ? t('treeMatch') : t('treeVaries') }}</span>
              </div>
            </div>
            <div>
              <div class="card-title mb-8">{{ t('skillsFound') }}</div>
              <div class="tag-list mb-8">
                <span class="chip" v-for="s in selected.skills" :key="s.id">{{ lang === 'zh' ? s.zh : s.en }}</span>
              </div>
              <div class="card-title mb-8">{{ t('matched') }}</div>
              <div class="tag-list mb-8">
                <span class="chip ok" v-for="s in selected.matched_skills" :key="s.id">{{ lang === 'zh' ? s.zh : s.en }}</span>
                <span class="small faint" v-if="!selected.matched_skills.length">-</span>
              </div>
              <div class="card-title mb-8">{{ t('missing') }}</div>
              <div class="tag-list mb-8">
                <span class="chip danger" v-for="s in selected.missing_skills" :key="s.id">{{ lang === 'zh' ? s.zh : s.en }}</span>
                <span class="small faint" v-if="!selected.missing_skills.length">-</span>
              </div>
              <div class="card-title mb-8">{{ t('highlights') }} / {{ t('gaps') }}</div>
              <div class="small muted" v-for="(h, i) in (lang === 'zh' ? selected.highlights_zh : selected.highlights_en)" :key="'h' + i">＋ {{ h }}</div>
              <div class="small muted" v-for="(g, i) in (lang === 'zh' ? selected.gaps_zh : selected.gaps_en)" :key="'g' + i">－ {{ g }}</div>
              <div class="card-title mb-8 mt-16">{{ t('projects') }} ({{ selected.project_count }})</div>
              <div class="proj" v-for="(p, i) in selected.projects" :key="i">{{ p }}</div>
              <div class="small faint" v-if="!selected.projects.length">-</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 面试 ================= -->
      <section v-if="page === 'interview'" class="fade-in">
        <div class="page-head"><h2>{{ t('interviewTitle') }}</h2><p>{{ t('interviewSub') }}</p></div>
        <div class="card" v-if="!session.started">
          <div class="empty">
            <div class="big">✦</div>
            <div class="bold">{{ t('pickCandidate') }}</div>
            <div class="small">{{ t('pickCandidateHint') }}</div>
            <button class="btn primary mt-12" @click="go('screen')">{{ t('navScreen') }}</button>
          </div>
        </div>
        <div class="chat-page" v-else>
          <div class="card" style="display:flex;flex-direction:column">
            <div class="card-head">
              <div class="card-title">{{ session.name }}</div>
              <div class="spacer"></div>
              <span class="chip accent">{{ t('answered') }} {{ session.records.length }} / {{ session.questions.length }}</span>
              <span class="chip" v-if="currentQuestion">{{ t('questionNo') }} {{ session.index + 1 }} {{ t('of') }} {{ session.questions.length }}</span>
            </div>
            <div class="bar mb-8"><i :style="{ width: progressPct + '%' }"></i></div>
            <div class="chat" ref="chatBox">
              <div class="msg" v-for="(m, i) in session.messages" :key="i" :class="m.role">
                <div class="avatar">{{ m.role === 'assistant' ? 'AI' : initials(session.name) }}</div>
                <div class="bubble">
                  <p v-for="(ln, j) in lines(m.text)" :key="j">{{ ln }}</p>
                  <div class="rubric" v-if="m.score">
                    <span class="chip" :class="m.score >= 4 ? 'ok' : (m.score === 3 ? 'warn' : 'danger')">{{ t('score') }} {{ m.score }} / 5</span>
                    <div class="rubric-bars">
                      <div class="rb"><span>{{ t('coverage') }}</span><div class="bar thin"><i :style="{ width: (m.rubric.coverage * 100) + '%' }"></i></div></div>
                      <div class="rb"><span>{{ t('length') }}</span><div class="bar thin"><i :style="{ width: (m.rubric.length * 100) + '%' }"></i></div></div>
                      <div class="rb"><span>{{ t('structure') }}</span><div class="bar thin"><i :style="{ width: (m.rubric.structure * 100) + '%' }"></i></div></div>
                      <div class="rb"><span>{{ t('specificity') }}</span><div class="bar thin"><i :style="{ width: (m.rubric.specificity * 100) + '%' }"></i></div></div>
                    </div>
                  </div>
                </div>
              </div>
              <div class="msg assistant" v-if="session.busy">
                <div class="avatar">AI</div>
                <div class="bubble"><span class="typing"><i></i><i></i><i></i></span></div>
              </div>
            </div>
            <div class="composer" v-if="!session.done">
              <textarea class="textarea" v-model="answerText" :placeholder="t('answerPlaceholder')" @keydown.enter.exact.prevent="submitAnswer"></textarea>
              <div class="col" style="gap:8px">
                <button class="btn primary" @click="submitAnswer" :disabled="session.busy || !answerText.trim()">{{ session.busy ? t('scoring') : t('sendAnswer') }}</button>
                <button class="btn ghost" @click="nextQuestion" v-if="session.records.length > session.index">{{ t('nextQuestion') }}</button>
                <button class="btn ghost" @click="finishInterview" v-if="session.records.length">{{ t('finish') }}</button>
              </div>
            </div>
            <div class="row mt-12" v-else>
              <button class="btn primary" @click="finishInterview">{{ t('scorecard') }}</button>
              <button class="btn ghost" @click="restartInterview">{{ t('restart') }}</button>
            </div>
          </div>

          <div class="col" style="gap:16px">
            <div class="card">
              <div class="card-title mb-8">{{ t('questionList') }}</div>
              <div class="q-item" v-for="(q, i) in session.questions" :key="q.id" :class="{ on: i === session.index }">
                <div class="between">
                  <span class="tiny">{{ t('questionNo') }} {{ i + 1 }}</span>
                  <span class="chip tiny" :class="q.type === 'technical' ? 'accent' : ''">{{ q.type === 'technical' ? t('technical') : t('behavioral') }}</span>
                </div>
                <div class="q-text">{{ lang === 'zh' ? q.zh : q.en }}</div>
                <div class="tiny faint" v-if="q.gap">{{ q.gap }} · {{ q.difficulty }}</div>
              </div>
            </div>
            <div class="card" v-if="session.card">
              <div class="card-title mb-8">{{ t('scorecard') }}</div>
              <div class="row" style="gap:14px;align-items:center">
                <div class="ring" v-html="UI.donut(session.card.average / 5, { size: 96, stroke: 9, color: 'var(--accent)' })"></div>
                <div>
                  <div class="bold">{{ t('average') }} {{ session.card.average }} / 5</div>
                  <div class="small" :class="session.card.average >= 3.4 ? 'ok-text' : 'danger-text'">{{ lang === 'zh' ? session.card.verdict_zh : session.card.verdict_en }}</div>
                  <div class="tiny faint">{{ lang === 'zh' ? session.card.summary_zh : session.card.summary_en }}</div>
                </div>
              </div>
              <div v-html="scorecardBars()"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('screenings') }}</div>
            <div class="empty" v-if="!history.screenings.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.screenings" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.count }} CV · #1 {{ h.top }}</div>
                  <button class="btn sm ghost" @click="deleteRecord('screening', h)">{{ t('remove') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
                <div class="tag-list mt-8">
                  <span class="chip tiny" v-for="(r, i) in h.ranking" :key="i">{{ r.name }} {{ r.total }}</span>
                </div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('interviews') }}</div>
            <div class="empty" v-if="!history.interviews.length"><div class="big">✦</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in history.interviews" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.candidate || '-' }} · {{ h.average }} / 5</div>
                  <button class="btn sm ghost" @click="deleteRecord('interview', h)">{{ t('remove') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.verdict_zh : h.verdict_en }}</div>
                <div class="tag-list mt-8">
                  <span class="chip tiny" v-for="(s, i) in h.scores" :key="i">{{ t('questionNo') }} {{ i + 1 }}: {{ s }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 设置 ================= -->
      <section v-if="page === 'settings'" class="fade-in">
        <div class="page-head"><h2>{{ t('settingsTitle') }}</h2><p>{{ t('settingsSub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('account') }}</div>
            <div class="kv mb-16">
              <dt>{{ t('username') }}</dt><dd class="mono">{{ user.username }}</dd>
              <dt>{{ t('displayName') }}</dt><dd>{{ user.display_name }}</dd>
              <dt>{{ t('role') }}</dt><dd>{{ user.role === 'admin' ? t('adminRole') : t('userRole') }}</dd>
              <dt>{{ t('time') }}</dt><dd>{{ user.created_at }}</dd>
            </div>
            <div class="field"><label class="label">{{ t('oldPassword') }}</label><input class="input" type="password" v-model="pwdForm.old_password" /></div>
            <div class="field"><label class="label">{{ t('newPassword') }}</label><input class="input" type="password" v-model="pwdForm.new_password" /></div>
            <button class="btn primary" @click="updatePassword">{{ t('updatePassword') }}</button>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('preferences') }}</div>
            <div class="between mb-16">
              <span class="small muted">{{ t('language') }}</span>
              <div class="seg"><button :class="{ on: lang === 'en' }" @click="lang !== 'en' && toggleLang()">English</button><button :class="{ on: lang === 'zh' }" @click="lang !== 'zh' && toggleLang()">中文</button></div>
            </div>
            <div class="between mb-16">
              <span class="small muted">{{ t('theme') }}</span>
              <div class="seg"><button :class="{ on: theme === 'dark' }" @click="theme !== 'dark' && toggleTheme()">{{ t('dark') }}</button><button :class="{ on: theme === 'light' }" @click="theme !== 'light' && toggleTheme()">{{ t('light') }}</button></div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n" :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
            </div>
            <textarea class="textarea" v-model="feedback.comment" :placeholder="t('comment')"></textarea>
            <button class="btn mt-12" @click="submitFeedback">{{ t('submitFeedback') }}</button>
          </div>
        </div>
        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('methodTitle') }}</div>
          <div class="tag-list">
            <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ lang === 'zh' ? m.zh : m.en }}</span>
          </div>
          <div class="divider"></div>
          <div class="small faint">{{ t('about') }}: {{ localText(meta.name_en, meta.name_zh) }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
        </div>
      </section>

      <!-- ================= 管理：用户 ================= -->
      <section v-if="page === 'users' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminUsers') }}</h2><p>{{ t('adminUsersSub') }}</p></div>
        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ userStats.total || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('admins') }}</div><div class="v">{{ userStats.admins || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('activeUsers') }}</div><div class="v">{{ userStats.active || 0 }}</div></div>
          <div class="stat"><div class="k">{{ t('todayNew') }}</div><div class="v">{{ userStats.today_new || 0 }}</div></div>
        </div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ t('navUsers') }}</div>
            <button class="btn primary sm" @click="createUser">{{ t('createUser') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('user') }}</th><th>{{ t('role') }}</th><th>{{ t('active') }}</th><th>{{ t('time') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="account in users" :key="account.id">
                <td><div class="user-cell"><div class="user-avatar">{{ initials(account.display_name) }}</div><div><div class="bold">{{ account.display_name }}</div><div class="tiny faint mono">{{ account.username }}</div></div></div></td>
                <td><span class="chip" :class="account.role === 'admin' ? 'accent' : ''">{{ account.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="account.active ? 'ok' : 'danger'">{{ account.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ account.created_at }}</td>
                <td class="right"><div class="actions">
                  <button class="btn sm ghost" @click="toggleActive(account)">{{ account.active ? t('inactive') : t('active') }}</button>
                  <button class="btn sm ghost" @click="resetUserPassword(account)">{{ t('resetPwd') }}</button>
                  <button class="btn sm danger" @click="deleteUser(account)">{{ t('deleteUser') }}</button>
                </div></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 管理：审计 ================= -->
      <section v-if="page === 'audit' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminAudit') }}</h2><p>{{ t('adminAuditSub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ audit.length }} {{ t('auditEvents') }}</div>
            <button class="btn sm" @click="exportAudit">{{ t('exportAudit') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('action') }}</th><th>{{ t('detailCol') }}</th></tr></thead>
            <tbody>
              <tr v-for="a in audit" :key="a.id">
                <td class="small faint nowrap">{{ a.ts }}</td>
                <td class="mono small">{{ a.username }}</td>
                <td><span class="chip">{{ a.action }}</span></td>
                <td class="small muted" style="word-break:break-word">{{ a.detail }}</td>
              </tr>
              <tr v-if="!audit.length"><td colspan="4" class="center faint" style="padding:28px">{{ t('noAudit') }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 管理：统计 ================= -->
      <section v-if="page === 'stats' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('adminStats') }}</h2><p>{{ t('adminStatsSub') }}</p></div>
        <div class="grid cols-4 mb-16" v-if="stats">
          <div class="stat"><div class="k">{{ t('totalUsers') }}</div><div class="v">{{ stats.users.total }}</div><div class="d">{{ t('activeUsers') }} {{ stats.users.active }}</div></div>
          <div class="stat"><div class="k">{{ t('totalRecords') }}</div><div class="v">{{ stats.records.total }}</div><div class="d">{{ Object.keys(stats.records.kinds).length }} kinds</div></div>
          <div class="stat"><div class="k">{{ t('auditEvents') }}</div><div class="v">{{ stats.audit.total }}</div><div class="d">{{ t('todayEvents') }} {{ stats.audit.today }}</div></div>
          <div class="stat"><div class="k">{{ t('uptime') }}</div><div class="v">{{ Math.floor(stats.uptime / 60) }}m</div><div class="d">{{ meta.port }}</div></div>
        </div>
        <div class="card" v-if="stats">
          <div class="card-title mb-8">{{ t('actionsDist') }}</div>
          <div v-html="actionBars()"></div>
        </div>
        <div class="card mt-16" v-if="result">
          <div class="card-title mb-8">{{ t('recommendation') }}</div>
          <div v-html="recommendationBars()"></div>
        </div>
      </section>
    </main>
  </div>
</div>
`,
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
