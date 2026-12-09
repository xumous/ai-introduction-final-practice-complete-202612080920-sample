// app.js —— “代码导师”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（英文默认，中文可切换）；
// 2. 示例代码与错误日志（离线演示数据）；
// 3. Vue 应用：登录 / 工作台 / 对话 / 知识点 / 练习 / 历史 / 设置 / 管理端；
// 4. 所有网络请求都通过 UI.request，统一处理令牌与错误。
//
// 为什么用 in-DOM 模板而不是 .vue 单文件组件：
// 单文件组件需要 Node 构建链；本项目要求“双击 EXE 就能跑”，所以直接把模板写成字符串，
// 由 vue.global.prod.js 自带的运行时编译器解析，部署零构建、零依赖。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 从全局 Vue 解构常用 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",                                                          // 通用“取消”按钮文案
            navWorkspace: "Workspace",
            navTutor: "Tutor chat",
            navConcepts: "Concepts",
            navPractice: "Practice",
            navHistory: "History",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navSettings: "Settings",
            workspaceTitle: "Analyze a submission",
            workspaceSub: "Paste code and the compiler/interpreter output. The tutor locates the cause and teaches the concept.",
            submission: "Your submission",
            code: "Code",
            errorLog: "Error log / judge output",
            analyze: "Analyze",
            analyzing: "Analyzing…",
            clear: "Clear",
            privacy: "Runs fully offline — nothing leaves this machine.",
            noReport: "No analysis yet",
            noReportHint: "Pick a sample on the left, or paste your own code and error log.",
            step1: "Paste code and the exact error text",
            step2: "Read the diagnosis and evidence",
            step3: "Reveal hints one level at a time",
            diagnoses: "Diagnoses",
            hints: "Socratic hints",
            nextHint: "Next hint",
            reveal: "Click to reveal",
            metrics: "Code metrics",
            tests: "Suggested test cases",
            discuss: "Discuss in tutor chat",
            export: "Export report",
            risk: "Failure risk",
            category: "Log class",
            line: "Line",
            mLines: "Lines",
            mComplexity: "Complexity",
            mLoopDepth: "Loop depth",
            mComment: "Comment ratio",
            mMaxFunc: "Longest function",
            mFunctions: "Functions",
            tutorChat: "Tutor chat",
            context: "Context",
            codeLoaded: "code attached",
            noCode: "no code attached",
            concept: "Concept",
            askPlaceholder: "Describe what you tried, or ask for a hint…",
            send: "Send",
            tutorRules: "How this tutor behaves",
            rule1: "It asks questions before giving conclusions.",
            rule2: "It never prints a complete solution.",
            rule3: "Every claim is tied to a line or a rule.",
            contextHint: "The chat uses the code and error log from the workspace. Analyze first for sharper answers.",
            openWorkspace: "Open workspace",
            conceptsTitle: "Concept map",
            conceptsSub: "Mastery is estimated from analyses and exercise attempts. Weakest concepts come first.",
            mastery: "Mastery",
            practice: "Practice",
            weakFirst: "Sorted by weakness",
            practiceTitle: "Adaptive practice",
            practiceSub: "Questions adapt to the selected concept and difficulty.",
            difficulty: "Difficulty",
            easy: "Easy",
            mixed: "Mixed",
            hard: "Hard",
            generate: "Generate questions",
            question: "Question",
            of: "of",
            check: "Check answer",
            next: "Next",
            correct: "Correct",
            wrong: "Not yet",
            explanation: "Explanation",
            masteryUp: "Mastery",
            finished: "Session finished",
            scoreLabel: "Score",
            again: "New session",
            historyTitle: "History",
            historySub: "Every analysis and exercise attempt is stored locally for this account.",
            analyses: "Code analyses",
            attempts: "Exercise attempts",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            dangerZone: "Local data",
            resetProgress: "Reset learning progress",
            resetConfirm: "Reset all concept mastery to 30%?",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Student",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",
            adminStats: "Analytics",
            adminStatsSub: "Usage, accounts and recent activity.",
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "A tutor that refuses to give you the answer.",
            authSub: "It reads your error log, locates the root cause, and asks the question that makes the fix obvious — the way a good TA would.",
            authPoint1: "Root-cause diagnosis from real tracebacks",
            authPoint2: "Three-level hints instead of spoilers",
            authPoint3: "Mastery tracking across 12 core concepts",
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "Already have an account?",
            noAccount: "New here?",
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",
            guestNote: "Sign in to save progress",
            chatGreeting: "Hi! I'm your code tutor. Paste code and the error log in the workspace, then ask me anything. I'll guide you with questions.",
            quick1: "Why does this fail?",
            quick2: "Give me a hint",
            quick3: "Explain the concept",
            quick4: "Show a similar example",
            quick5: "Just give me the answer",
            blockedTitle: "Answer withheld on purpose",
            hintLevel: "Hint level",
            allHints: "All hints revealed",
            noQuestions: "Generate a set of questions to start.",
            sessionDone: "You answered {n} questions. Review the explanations, then start a new session.",
            createdAt: "Created",
            resetTo: "Reset to 30%",
            deleted: "Deleted",
            saved: "Saved",
            welcomeUser: "Signed in as",
            methodTitle: "AI methods used",
            about: "About this build",
            sample1: "NameError",
            sample2: "IndexError",
            sample3: "Off-by-one",
            sample4: "ZeroDivision",
            sample5: "Nested loops",
            codeSize: "chars",
            logSize: "chars",
            lastScore: "Last score",
        },
        zh: {                                                                        // 中文
            cancel: "取消",                                                             // 通用“取消”按钮文案
            navWorkspace: "工作台",
            navTutor: "导师对话",
            navConcepts: "知识点",
            navPractice: "练习",
            navHistory: "历史记录",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navSettings: "设置",
            workspaceTitle: "提交代码分析",
            workspaceSub: "粘贴代码与解释器输出，导师会定位根因并讲清概念，而不是直接给答案。",
            submission: "你的提交",
            code: "代码",
            errorLog: "错误日志 / 判题输出",
            analyze: "开始分析",
            analyzing: "分析中…",
            clear: "清空",
            privacy: "全程离线计算，数据不会离开本机。",
            noReport: "还没有分析结果",
            noReportHint: "点击左侧示例，或粘贴你自己的代码与错误日志。",
            step1: "粘贴代码与完整报错",
            step2: "阅读诊断与证据",
            step3: "逐层解锁提示",
            diagnoses: "诊断结论",
            hints: "苏格拉底式提示",
            nextHint: "下一层提示",
            reveal: "点击解锁",
            metrics: "代码度量",
            tests: "建议补充的测试",
            discuss: "到导师对话中讨论",
            export: "导出报告",
            risk: "失败风险",
            category: "日志分类",
            line: "行号",
            mLines: "行数",
            mComplexity: "圈复杂度",
            mLoopDepth: "循环嵌套",
            mComment: "注释比例",
            mMaxFunc: "最长函数",
            mFunctions: "函数数量",
            tutorChat: "导师对话",
            context: "上下文",
            codeLoaded: "已附带代码",
            noCode: "未附带代码",
            concept: "知识点",
            askPlaceholder: "说说你尝试过什么，或直接要一个提示…",
            send: "发送",
            tutorRules: "这位导师的行为准则",
            rule1: "先提问，再给结论。",
            rule2: "绝不输出完整答案。",
            rule3: "每个判断都对应到具体行或规则。",
            contextHint: "对话会使用工作台中的代码与日志；先分析一次，回答会更精准。",
            openWorkspace: "打开工作台",
            conceptsTitle: "知识点地图",
            conceptsSub: "掌握度由分析与练习共同估计，最薄弱的知识点排在最前。",
            mastery: "掌握度",
            practice: "去练习",
            weakFirst: "按薄弱程度排序",
            practiceTitle: "自适应练习",
            practiceSub: "题目根据知识点与难度动态生成。",
            difficulty: "难度",
            easy: "简单",
            mixed: "混合",
            hard: "困难",
            generate: "生成题目",
            question: "第",
            of: "题，共",
            check: "提交答案",
            next: "下一题",
            correct: "回答正确",
            wrong: "还不对",
            explanation: "解析",
            masteryUp: "掌握度",
            finished: "本组练习完成",
            scoreLabel: "得分",
            again: "再来一组",
            historyTitle: "历史记录",
            historySub: "每次分析与练习都会保存在当前账号下（本地数据库）。",
            analyses: "代码分析",
            attempts: "练习记录",
            noHistory: "暂无记录。",
            delete: "删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            dangerZone: "本地数据",
            resetProgress: "重置学习进度",
            resetConfirm: "确定把所有知识点掌握度重置为 30%？",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "学生",
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detail: "详情",
            noAudit: "暂无事件。",
            adminStats: "数据统计",
            adminStatsSub: "使用情况、账号与近期活跃度。",
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "一个拒绝直接给你答案的导师。",
            authSub: "它读你的报错、定位根因，然后问出那个让修复变得显然的问题——就像一位好助教。",
            authPoint1: "基于真实 traceback 的根因诊断",
            authPoint2: "三层提示，而不是剧透",
            authPoint3: "覆盖 12 个核心知识点的掌握度追踪",
            username: "用户名",
            password: "密码",
            pleaseWait: "请稍候…",
            demoAccounts: "演示账号",
            demoHint: "admin / Admin@2026 · student / Student@2026",
            haveAccount: "已有账号？",
            noAccount: "第一次来？",
            offline: "离线 · 本地计算",
            online: "在线",
            port: "端口",
            signOut: "退出",
            guestNote: "登录后可保存进度",
            chatGreeting: "你好！我是你的代码导师。先在工作台粘贴代码和报错，然后随便问。我会用提问引导你。",
            quick1: "为什么会报错？",
            quick2: "给我一个提示",
            quick3: "解释这个知识点",
            quick4: "举一个类似的例子",
            quick5: "直接把答案给我",
            blockedTitle: "故意不提供答案",
            hintLevel: "提示层级",
            allHints: "全部提示已解锁",
            noQuestions: "生成一组题目开始练习。",
            sessionDone: "你完成了 {n} 道题。看完解析后再来一组吧。",
            createdAt: "创建于",
            resetTo: "已重置为 30%",
            deleted: "已删除",
            saved: "已保存",
            welcomeUser: "当前登录",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            sample1: "变量未定义",
            sample2: "下标越界",
            sample3: "差一错误",
            sample4: "除零",
            sample5: "嵌套循环",
            codeSize: "字符",
            logSize: "字符",
            lastScore: "上次得分",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 示例数据
    const SAMPLES = [                                                              // 内置示例，保证离线也有东西可演示
        {
            name_en: "NameError", name_zh: "变量未定义",                                  // 名称
            code: "def average(nums):\n    total = 0\n    for n in nums:\n        total += n\n    return total / len(nums)\n\nprint(avarage([1, 2, 3]))\n",  // 代码
            log: 'Traceback (most recent call last):\n  File "main.py", line 7, in <module>\n    print(avarage([1, 2, 3]))\nNameError: name \'avarage\' is not defined\n',  // 日志
        },
        {
            name_en: "IndexError", name_zh: "下标越界",                                   // 名称
            code: "items = [10, 20, 30]\nfor i in range(len(items) + 1):\n    print(items[i])\n",  // 代码
            log: 'Traceback (most recent call last):\n  File "main.py", line 3, in <module>\n    print(items[i])\nIndexError: list index out of range\n',  // 日志
        },
        {
            name_en: "Off-by-one", name_zh: "差一错误",                                   // 名称
            code: "def count_down(n):\n    result = []\n    i = n\n    while i >= 0:\n        result.append(i)\n        i -= 1\n    return result\n\nprint(count_down(3))\n",  // 代码
            log: "wrong answer: expected [3, 2, 1] but got [3, 2, 1, 0]\n",               // 日志（判题风格）
        },
        {
            name_en: "ZeroDivision", name_zh: "除零",                                     // 名称
            code: "def mean(values):\n    return sum(values) / len(values)\n\nprint(mean([]))\n",  // 代码
            log: 'Traceback (most recent call last):\n  File "main.py", line 4, in <module>\n    print(mean([]))\n  File "main.py", line 2, in mean\n    return sum(values) / len(values)\nZeroDivisionError: division by zero\n',  // 日志
        },
        {
            name_en: "Nested loops", name_zh: "嵌套循环",                                 // 名称
            code: "def has_duplicate(nums):\n    for i in range(len(nums)):\n        for j in range(len(nums)):\n            if i != j and nums[i] == nums[j]:\n                return True\n    return False\n",  // 代码
            log: "time limit exceeded on test 12\n",                                      // 日志
        },
    ];                                                                             // 示例结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Code Tutor Agent",
                name_zh: "代码导师智能体",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17831,
                version: "1.0.0",
                accent: "#4f7cff",
                accent2: "#22d3a6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言：默认英文
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("workspace");                                              // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 工作台状态
            const language = ref("python");                                             // 提交语言
            const code = ref("");                                                       // 代码
            const log = ref("");                                                        // 错误日志
            const report = ref(null);                                                   // 分析报告
            const busy = ref(false);                                                    // 分析中
            const visibleHints = ref(1);                                                // 已解锁提示层数
            const sampleIndex = ref(-1);                                                // 当前示例下标

            // ---------------- 对话状态
            const chat = ref([]);                                                       // 消息列表
            const chatInput = ref("");                                                  // 输入框
            const chatBusy = ref(false);                                                // 回复中
            const followups = ref([]);                                                  // 推荐追问
            const chatBox = ref(null);                                                  // 聊天容器（滚动用）

            // ---------------- 知识点 / 练习状态
            const concepts = ref([]);                                                   // 知识点列表
            const progress = ref({});                                                   // 掌握度
            const selectedConcept = ref("syntax");                                      // 当前练习知识点
            const difficulty = ref("mixed");                                            // 难度
            const questions = ref([]);                                                  // 题目列表
            const qIndex = ref(0);                                                      // 当前题号
            const selectedAnswer = ref(null);                                           // 已选答案
            const checkResult = ref(null);                                              // 判题结果
            const sessionScore = ref({correct: 0, total: 0});                          // 本组得分
            const practiceDone = ref(false);                                            // 是否完成

            // ---------------- 历史 / 管理状态
            const history = ref([]);                                                    // 记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? zh : en;                                     // 按语言返回
            };
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {                                                             // 页面 -> 翻译键
                    workspace: "workspaceTitle",
                    tutor: "tutorChat",
                    concepts: "conceptsTitle",
                    practice: "practiceTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats",
                };                                                                        // 映射结束
                return t(map[page.value] || "workspaceTitle");                            // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [                                                          // 第一组：工作区
                    {
                        label: t("navWorkspace"),                                             // 分组名
                        items: [                                                              // 项目
                            {id: "workspace", icon: "⌁", key: "navWorkspace"},                 // 工作台
                            {id: "tutor", icon: "✦", key: "navTutor"},                         // 对话
                            {id: "concepts", icon: "◈", key: "navConcepts"},                   // 知识点
                            {id: "practice", icon: "◎", key: "navPractice"},                   // 练习
                            {id: "history", icon: "◷", key: "navHistory"},                     // 历史
                        ],
                    },
                ];                                                                        // 第一组结束
                if (user.value && user.value.role === "admin") {                          // 管理员追加第二组
                    groups.push({                                                           // 添加
                        label: t("navAdmin"),                                                 // 分组名
                        items: [                                                              // 管理项
                            {id: "users", icon: "☷", key: "navUsers"},                        // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                        // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                        // 统计
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                            // 返回
            });
            const scoreColor = computed(function () {                                   // 分数环颜色
                if (!report.value) {
                    return "var(--accent)";
                }                             // 无报告
                const s = report.value.score;                                             // 分数
                return s >= 80 ? "var(--ok)" : (s >= 55 ? "var(--warn)" : "var(--danger)"); // 三档
            });
            const metricList = computed(function () {                                   // 指标列表（带进度条比例）
                if (!report.value) {
                    return [];
                }                                          // 无报告
                const m = report.value.metrics;                                            // 度量
                return [                                                                  // 组装
                    {key: "mLines", value: m.lines, pct: Math.min(100, m.lines)},          // 行数
                    {key: "mComplexity", value: m.complexity, pct: Math.min(100, m.complexity * 5)},  // 复杂度
                    {key: "mLoopDepth", value: m.loop_depth, pct: Math.min(100, m.loop_depth * 25)},  // 嵌套
                    {
                        key: "mComment",
                        value: (m.comment_ratio * 100).toFixed(0) + "%",
                        pct: Math.min(100, m.comment_ratio * 200)
                    },  // 注释
                    {key: "mMaxFunc", value: m.max_function_length, pct: Math.min(100, m.max_function_length * 2)},  // 最长函数
                    {key: "mFunctions", value: m.functions, pct: Math.min(100, m.functions * 10)},  // 函数数
                ];                                                                        // 结束
            });
            const quickPrompts = computed(function () {                                 // 快捷提问
                return [t("quick1"), t("quick2"), t("quick3"), t("quick4"), t("quick5")];  // 五条
            });
            const currentQuestion = computed(function () {                              // 当前题目
                return questions.value[qIndex.value] || null;                             // 可能为空
            });
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const analysisHistory = computed(function () {                              // 分析历史
                return history.value.filter(function (h) {
                    return h.type === "analysis";
                });  // 过滤
            });
            const attemptHistory = computed(function () {                               // 练习历史
                return history.value.filter(function (h) {
                    return h.type === "attempt";
                });  // 过滤
            });

            // ---------------- 通用方法
            function toggleLang() {                                                      // 切换中英文
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html lang
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                        // 页面跳转
                page.value = target;                                                       // 设置页面
                if (target === "history") {
                    loadHistory();
                }                               // 历史需要刷新
                if (target === "users") {
                    loadUsers();
                }                                   // 用户
                if (target === "audit") {
                    loadAudit();
                }                                   // 审计
                if (target === "stats") {
                    loadStats();
                }                                   // 统计
                if (target === "concepts") {
                    loadConcepts();
                }                             // 知识点
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function conceptName(id) {                                                   // 知识点显示名
                const found = concepts.value.find(function (c) {
                    return c.id === id;
                });    // 查找
                if (found) {
                    return localText(found.en, found.zh);
                }                       // 用列表
                return id || "-";                                                          // 兜底
            }

            function lines(text) {                                                       // 按换行拆段（聊天渲染）
                return String(text || "").split("\n");                                     // 返回数组
            }

            function scrollChat() {                                                      // 聊天滚到底部
                nextTick(function () {                                                     // 等 DOM 更新
                    if (chatBox.value) {
                        chatBox.value.scrollTop = chatBox.value.scrollHeight;
                    }  // 设置滚动位置
                });
            }

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                authBusy.value = true;                                                     // 标记请求中
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                              // 登录体
                        ? {username: authForm.username, password: authForm.password}      // 两个字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                               // 请求
                    UI.setToken(data.token);                                              // 保存令牌
                    await afterLogin(data.user);                                          // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                     // 提示
                } catch (e) {                                                           // 失败
                    UI.toast(e.message, "error");                                         // 提示错误
                } finally {                                                             // 收尾
                    authBusy.value = false;                                               // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                      // 登录后的初始化
                user.value = userData;                                                   // 保存用户
                page.value = "workspace";                                                // 回到工作台
                chat.value = [{role: "assistant", text: t("chatGreeting")}];           // 欢迎语
                await Promise.all([loadConcepts(), loadProgress()]);                     // 并行加载
            }

            async function logout() {                                                  // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                         // 清令牌
                user.value = null;                                                       // 清用户
                chat.value = [];                                                         // 清聊天
                page.value = "workspace";                                                // 回工作台
            }

            function handleUnauthorized() {                                            // 401 回调
                user.value = null;                                                       // 回到登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 工作台
            function loadSample(index) {                                               // 载入示例
                const s = SAMPLES[index];                                                // 取示例
                sampleIndex.value = index;                                               // 记录选中
                code.value = s.code;                                                     // 填代码
                log.value = s.log;                                                       // 填日志
                report.value = null;                                                     // 清旧结果
                visibleHints.value = 1;                                                  // 重置提示
            }

            function clearAll() {                                                      // 清空
                code.value = "";                                                         // 清代码
                log.value = "";                                                          // 清日志
                report.value = null;                                                     // 清结果
                sampleIndex.value = -1;                                                  // 取消示例选中
            }

            async function analyze() {                                                 // 执行分析
                if (!code.value.trim() && !log.value.trim()) {                           // 空输入
                    UI.toast(t("noReportHint"), "warn");                                   // 提示
                    return;                                                                // 结束
                }
                busy.value = true;                                                       // 忙碌
                try {
                    report.value = await UI.post("/api/engine/analyze", {
                        code: code.value,
                        error_log: log.value,
                        language: language.value
                    });  // 请求
                    visibleHints.value = 1;                                                // 重置提示层
                    await loadConcepts();                                                  // 刷新知识点掌握度
                    if (report.value && report.value.diagnoses.length) {                   // 有诊断
                        UI.toast(t("saved"), "ok");                                          // 提示
                    }
                } catch (e) {                                                            // 失败
                    UI.toast(e.message, "error");                                          // 提示
                } finally {                                                              // 收尾
                    busy.value = false;                                                    // 解除忙碌
                }
            }

            function revealHint() {                                                     // 解锁下一层提示
                if (report.value && visibleHints.value < report.value.hints.length) {     // 还有提示
                    visibleHints.value += 1;                                               // 加一
                }
            }

            function askAboutReport() {                                                 // 带着上下文去聊天
                page.value = "tutor";                                                     // 切页
                send(t("quick1"));                                                        // 自动发问
            }

            function downloadReport() {                                                 // 导出报告
                if (!report.value) {
                    return;
                }                                            // 无报告
                UI.download("code-tutor-report.json", JSON.stringify(report.value, null, 2), "application/json");  // 下载
            }

            // ---------------- 对话
            async function send(text) {                                                 // 发送消息
                const message = (text !== undefined ? text : chatInput.value).trim();      // 取文本
                if (!message || chatBusy.value) {
                    return;
                }                               // 空或忙碌
                chat.value.push({role: "user", text: message});                         // 加入用户消息
                chatInput.value = "";                                                     // 清输入
                chatBusy.value = true;                                                    // 忙碌
                scrollChat();                                                             // 滚到底
                try {
                    const data = await UI.post("/api/engine/chat", {                        // 请求
                        message: message,                                                     // 消息
                        code: code.value,                                                     // 上下文代码
                        error_log: log.value,                                                 // 上下文日志
                        lang: lang.value,                                                     // 语言
                        history: chat.value.slice(-8),                                        // 最近 8 条
                    });
                    chat.value.push({role: "assistant", text: data.reply, blocked: data.blocked});  // 加入回复
                    followups.value = data.followups || [];                                 // 推荐追问
                    scrollChat();                                                           // 滚动
                } catch (e) {                                                             // 失败
                    chat.value.push({role: "assistant", text: "Error: " + e.message});    // 显示错误
                } finally {                                                               // 收尾
                    chatBusy.value = false;                                                 // 解除忙碌
                }
            }

            // ---------------- 知识点 / 进度
            async function loadConcepts() {                                            // 拉取知识点
                try {
                    const data = await UI.get("/api/engine/concepts");                      // 请求
                    concepts.value = data.concepts;                                         // 列表
                    progress.value = data.progress;                                         // 掌握度
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误提示
            }

            async function loadProgress() {                                            // 拉取进度
                try {
                    const data = await UI.get("/api/engine/progress");                      // 请求
                    progress.value = data.progress;                                         // 更新
                } catch (e) { /* 静默失败，不打扰使用 */
                }
            }

            function startPractice(conceptId) {                                        // 从知识点进入练习
                selectedConcept.value = conceptId;                                       // 设置知识点
                page.value = "practice";                                                 // 切页
                generateQuestions();                                                     // 生成题目
            }

            // ---------------- 练习
            async function generateQuestions() {                                       // 生成题目
                try {
                    const data = await UI.get("/api/engine/exercises?concept=" + encodeURIComponent(selectedConcept.value) + "&difficulty=" + difficulty.value + "&count=3");  // 请求
                    questions.value = data.exercises;                                       // 题目
                    qIndex.value = 0;                                                       // 重置题号
                    selectedAnswer.value = null;                                            // 清选择
                    checkResult.value = null;                                               // 清结果
                    sessionScore.value = {correct: 0, total: 0};                          // 重置得分
                    practiceDone.value = false;                                             // 未完成
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            function chooseAnswer(index) {                                             // 选择选项
                if (checkResult.value) {
                    return;
                }                                        // 已判题则锁定
                selectedAnswer.value = index;                                             // 记录
            }

            async function checkAnswer() {                                             // 提交答案
                const q = currentQuestion.value;                                          // 当前题
                if (!q || selectedAnswer.value === null) {
                    return;
                }                      // 未选择
                try {
                    const data = await UI.post("/api/engine/exercises/check", {
                        concept: selectedConcept.value,
                        exercise: q,
                        answer: selectedAnswer.value
                    });  // 请求
                    checkResult.value = data;                                              // 结果
                    sessionScore.value.total += 1;                                         // 总题数
                    if (data.correct) {
                        sessionScore.value.correct += 1;
                    }                 // 正确数
                    progress.value[selectedConcept.value] = data.mastery_after;            // 更新掌握度
                    const idx = concepts.value.findIndex(function (c) {
                        return c.id === selectedConcept.value;
                    });  // 找知识点卡片
                    if (idx >= 0) {
                        concepts.value[idx].mastery = data.mastery_after;
                    }     // 同步卡片显示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            function nextQuestion() {                                                  // 下一题
                if (qIndex.value + 1 >= questions.value.length) {                        // 最后一题
                    practiceDone.value = true;                                             // 完成
                    return;                                                                // 结束
                }
                qIndex.value += 1;                                                       // 题号加一
                selectedAnswer.value = null;                                             // 清选择
                checkResult.value = null;                                                // 清结果
            }

            // ---------------- 历史
            async function loadHistory() {                                             // 加载历史
                try {
                    const a = await UI.get("/api/records?kind=code_analysis");              // 分析记录
                    const b = await UI.get("/api/records?kind=exercise_attempt");           // 练习记录
                    history.value = [                                                      // 合并
                        ...a.map(function (r) {
                            return {...r, type: "analysis"};
                        }),         // 标记类型
                        ...b.map(function (r) {
                            return {...r, type: "attempt"};
                        }),          // 标记类型
                    ].sort(function (x, y) {
                        return y.id - x.id;
                    });                         // 新的在前
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteRecord(item) {                                        // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                // 删除
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                          // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                          // 修改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);              // 请求
                    UI.setToken(data.token);                                               // 更新令牌
                    pwdForm.old_password = "";                                             // 清表单
                    pwdForm.new_password = "";                                             // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                   // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function submitFeedback() {                                          // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function resetProgress() {                                           // 重置进度
                const ok = await UI.confirm(t("resetProgress"), t("resetConfirm"));       // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    const data = await UI.post("/api/engine/progress/reset", {});           // 请求
                    progress.value = data.progress;                                         // 更新
                    await loadConcepts();                                                   // 刷新卡片
                    UI.toast(t("resetTo"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                               // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                          // 请求
                    users.value = data.users;                                               // 用户
                    userStats.value = data.stats;                                           // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function createUser() {                                              // 新建用户
                let payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                              // 弹窗
                    title: t("createUser"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                             // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                   // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                  // 确认
                            onClick: function (box) {                                           // 读取表单
                                payload.username = box.querySelector("#cu-name").value;           // 用户名
                                payload.password = box.querySelector("#cu-pass").value;           // 密码
                                payload.display_name = box.querySelector("#cu-display").value;    // 显示名
                                payload.role = box.querySelector("#cu-role").value;               // 角色
                            },
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                              // 取消
                try {
                    await UI.post("/api/admin/users", payload);                             // 请求
                    UI.toast(t("userCreated"), "ok");                                       // 提示
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function toggleActive(u) {                                           // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});       // 请求
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function resetUserPassword(u) {                                      // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");       // 输入
                if (!value) {
                    return;
                }                                                   // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function deleteUser(u) {                                             // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));         // 确认
                if (!ok) {
                    return;
                }                                                      // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                               // 请求
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function loadAudit() {                                               // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function exportAudit() {                                             // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌请求
                    const blob = await resp.blob();                                         // 二进制
                    const url = URL.createObjectURL(blob);                                  // 临时地址
                    const a = document.createElement("a");                                  // 链接
                    a.href = url;                                                           // 地址
                    a.download = "audit.csv";                                               // 文件名
                    a.click();                                                              // 下载
                    URL.revokeObjectURL(url);                                               // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function loadStats() {                                               // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                   // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function actionBars() {                                                    // 动作分布柱状图
                if (!stats.value) {
                    return "";
                }                                          // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                   // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                              // 页面挂载
                UI.onUnauthorized = handleUnauthorized;                                   // 注册 401 回调
                UI.setTheme(theme.value);                                                 // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 拉元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#4f7cff");  // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#22d3a6");  // 辅助色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 元信息失败不阻塞登录 */
                }
                if (UI.getToken()) {                                                      // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                              // 校验会话
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效则清掉
                }
                if (!chat.value.length) {
                    chat.value = [{role: "assistant", text: t("chatGreeting")}];
                }  // 首条欢迎
            });

            function hexToSoft(hex) {                                                   // 把十六进制色转成淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                          // 匹配
                if (!m) {
                    return "rgba(79,124,255,0.14)";
                }                              // 默认
                const n = parseInt(m[1], 16);                                            // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;              // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                       // 返回淡色
            }

            // ---------------- 暴露给模板
            return {                                                                    // setup 返回值
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                language, code, log, report, busy, visibleHints, sampleIndex, samples: SAMPLES,  // 工作台
                chat, chatInput, chatBusy, followups, chatBox, quickPrompts, lines,        // 对话
                concepts, progress, selectedConcept, difficulty, questions, qIndex,       // 概念 / 练习
                selectedAnswer, checkResult, sessionScore, practiceDone, currentQuestion,
                history, users, userStats, audit, stats, pwdForm, feedback,                // 历史 / 管理
                analysisHistory, attemptHistory,                                          // 历史子列表
                navGroups, pageTitle, scoreColor, metricList, isAdmin,                    // 计算属性
                toggleLang, toggleTheme, go, initials, conceptName, localText,             // 工具
                submitAuth, logout, loadSample, clearAll, analyze, revealHint,             // 工作台方法
                askAboutReport, downloadReport, send,                                     // 对话方法
                loadConcepts, loadProgress, startPractice, generateQuestions,              // 知识点方法
                chooseAnswer, checkAnswer, nextQuestion, loadHistory, deleteRecord,        // 练习 / 历史
                updatePassword, submitFeedback, resetProgress,                            // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,         // 管理
                loadAudit, exportAudit, loadStats, actionBars,                             // 管理
            };                                                                          // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">CT</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 01</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('workspaceSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('tutorRules') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('conceptsSub') }}</span></div></div>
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
      <div class="brand-mark">CT</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 01 · AI Tutor</div>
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
      <!-- ================= 工作台 ================= -->
      <section v-if="page === 'workspace'" class="fade-in">
        <div class="page-head">
          <h2>{{ t('workspaceTitle') }}</h2>
          <p>{{ t('workspaceSub') }}</p>
        </div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('submission') }}</div>
              <div class="spacer"></div>
              <select class="select" style="width:150px" v-model="language">
                <option value="python">Python</option>
                <option value="javascript">JavaScript</option>
                <option value="c">C / C++</option>
              </select>
            </div>
            <div class="samples">
              <button class="sample" v-for="(s, i) in samples" :key="i" :class="{ on: sampleIndex === i }" @click="loadSample(i)">
                {{ lang === 'zh' ? s.name_zh : s.name_en }}
              </button>
            </div>
            <div class="field">
              <label class="label">{{ t('code') }}</label>
              <textarea class="editor" v-model="code" spellcheck="false" placeholder="def solve(nums): ..."></textarea>
              <div class="editor-foot"><span>{{ code.length }} {{ t('codeSize') }}</span><span class="mono" v-if="sampleIndex >= 0">{{ lang === 'zh' ? samples[sampleIndex].name_zh : samples[sampleIndex].name_en }}</span></div>
            </div>
            <div class="field">
              <label class="label">{{ t('errorLog') }}</label>
              <textarea class="editor log" v-model="log" spellcheck="false" placeholder="Traceback (most recent call last): ..."></textarea>
              <div class="editor-foot"><span>{{ log.length }} {{ t('logSize') }}</span></div>
            </div>
            <div class="row wrap">
              <button class="btn primary" @click="analyze" :disabled="busy">{{ busy ? t('analyzing') : t('analyze') }}</button>
              <button class="btn ghost" @click="clearAll">{{ t('clear') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
          </div>

          <div class="card">
            <div class="empty" v-if="!report">
              <div class="big">⌁</div>
              <div class="bold">{{ t('noReport') }}</div>
              <div class="small">{{ t('noReportHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:340px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
              </div>
            </div>
            <div v-else class="fade-in">
              <div class="result-head">
                <div class="ring" v-html="UI.donut(report.score / 100, { size: 104, stroke: 10, color: scoreColor })"></div>
                <div class="summary">
                  <h3>{{ lang === 'zh' ? report.summary_zh : report.summary_en }}</h3>
                  <div class="score-meta">
                    <span class="chip" :class="report.risk > 0.6 ? 'danger' : (report.risk > 0.35 ? 'warn' : 'ok')">{{ t('risk') }} {{ UI.pct(report.risk) }}</span>
                    <span class="chip">{{ t('category') }}: {{ report.category }}</span>
                    <span class="chip" v-if="report.exception.line">{{ t('line') }} {{ report.exception.line }}</span>
                  </div>
                </div>
              </div>
              <div class="exception" v-if="report.exception.type !== 'Unknown'">
                <span class="etype">{{ report.exception.type }}</span>: {{ report.exception.message }}
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('diagnoses') }}</div>
              <div class="diag" v-for="(d, i) in report.diagnoses" :key="i" :class="d.severity">
                <div class="top">
                  <span class="title">{{ lang === 'zh' ? d.title_zh : d.title_en }}</span>
                  <span class="spacer" style="flex:1"></span>
                  <span class="chip" :class="d.severity === 'high' ? 'danger' : (d.severity === 'medium' ? 'warn' : 'accent')">{{ d.severity }}</span>
                </div>
                <div class="body">{{ lang === 'zh' ? d.detail_zh : d.detail_en }}</div>
              </div>
              <div class="divider"></div>
              <div class="between mb-8">
                <div class="card-title">{{ t('hints') }}</div>
                <button class="btn sm ghost" @click="revealHint">{{ t('nextHint') }} ({{ visibleHints }}/{{ report.hints.length }})</button>
              </div>
              <div class="hints">
                <div class="hint" v-for="(h, i) in report.hints" :key="i" :class="{ locked: i >= visibleHints }">
                  <div class="lvl">{{ t('hintLevel') }} {{ i + 1 }}</div>
                  <div class="text">{{ lang === 'zh' ? h.zh : h.en }}</div>
                  <div class="unlock" v-if="i >= visibleHints" @click="visibleHints = i + 1">{{ t('reveal') }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('metrics') }}</div>
              <div class="metrics">
                <div class="metric" v-for="m in metricList" :key="m.key">
                  <div class="m-top"><span>{{ t(m.key) }}</span><span class="m-val">{{ m.value }}</span></div>
                  <div class="bar"><i :style="{ width: m.pct + '%' }"></i></div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('tests') }}</div>
              <div class="tag-list">
                <span class="chip" v-for="(tc, i) in report.tests" :key="i">{{ lang === 'zh' ? tc.zh : tc.en }}</span>
              </div>
              <div class="row mt-16">
                <button class="btn" @click="askAboutReport">{{ t('discuss') }}</button>
                <button class="btn ghost" @click="downloadReport">{{ t('export') }}</button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 导师对话 ================= -->
      <section v-if="page === 'tutor'" class="fade-in">
        <div class="page-head"><h2>{{ t('tutorChat') }}</h2><p>{{ t('contextHint') }}</p></div>
        <div class="chat-page">
          <div class="card" style="display:flex;flex-direction:column">
            <div class="card-head">
              <div class="card-title">{{ localText(meta.name_en, meta.name_zh) }}</div>
              <div class="spacer"></div>
              <div class="ctx"><span>{{ code ? t('codeLoaded') : t('noCode') }}</span><span v-if="report">{{ t('concept') }}: {{ conceptName(report.concept) }}</span></div>
            </div>
            <div class="chat" ref="chatBox">
              <div class="msg" v-for="(m, i) in chat" :key="i" :class="m.role">
                <div class="avatar">{{ m.role === 'assistant' ? 'AI' : initials(user.display_name) }}</div>
                <div class="bubble">
                  <p v-for="(ln, j) in lines(m.text)" :key="j">{{ ln }}</p>
                  <div class="tiny faint mt-8" v-if="m.blocked">{{ t('blockedTitle') }}</div>
                </div>
              </div>
              <div class="msg assistant" v-if="chatBusy">
                <div class="avatar">AI</div>
                <div class="bubble"><span class="typing"><i></i><i></i><i></i></span></div>
              </div>
            </div>
            <div class="quick mt-12">
              <button v-for="(q, i) in quickPrompts" :key="i" @click="send(q)">{{ q }}</button>
            </div>
            <div class="composer">
              <textarea class="textarea" v-model="chatInput" @keydown.enter.exact.prevent="send()" :placeholder="t('askPlaceholder')"></textarea>
              <button class="btn primary" @click="send()" :disabled="chatBusy || !chatInput.trim()">{{ t('send') }}</button>
            </div>
            <div class="quick mt-8" v-if="followups.length">
              <button v-for="(f, i) in followups" :key="i" @click="send(f)">{{ f }}</button>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('tutorRules') }}</div>
            <div class="col small muted">
              <div class="row"><span class="chip accent">1</span>{{ t('rule1') }}</div>
              <div class="row"><span class="chip accent">2</span>{{ t('rule2') }}</div>
              <div class="row"><span class="chip accent">3</span>{{ t('rule3') }}</div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('context') }}</div>
            <div class="small faint">{{ t('contextHint') }}</div>
            <button class="btn block mt-12" @click="go('workspace')">{{ t('openWorkspace') }}</button>
          </div>
        </div>
      </section>

      <!-- ================= 知识点 ================= -->
      <section v-if="page === 'concepts'" class="fade-in">
        <div class="page-head"><h2>{{ t('conceptsTitle') }}</h2><p>{{ t('conceptsSub') }}</p></div>
        <div class="grid cols-3">
          <div class="card concept-card" v-for="c in concepts" :key="c.id" @click="startPractice(c.id)">
            <div class="between">
              <div class="name">{{ lang === 'zh' ? c.zh : c.en }}</div>
              <span class="chip" :class="c.mastery >= 0.7 ? 'ok' : (c.mastery >= 0.45 ? 'warn' : 'danger')">{{ Math.round(c.mastery * 100) }}%</span>
            </div>
            <div class="desc">{{ lang === 'zh' ? c.desc_zh : c.desc_en }}</div>
            <div class="bar"><i :style="{ width: (c.mastery * 100) + '%' }"></i></div>
            <div class="between mt-12">
              <span class="tiny faint">{{ t('mastery') }}</span>
              <span class="tiny hl">{{ t('practice') }} →</span>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 练习 ================= -->
      <section v-if="page === 'practice'" class="fade-in">
        <div class="page-head"><h2>{{ t('practiceTitle') }}</h2><p>{{ t('practiceSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:200px">
              <label class="label">{{ t('concept') }}</label>
              <select class="select" v-model="selectedConcept">
                <option v-for="c in concepts" :key="c.id" :value="c.id">{{ lang === 'zh' ? c.zh : c.en }}</option>
              </select>
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('difficulty') }}</label>
              <div class="seg">
                <button :class="{ on: difficulty === 'easy' }" @click="difficulty = 'easy'">{{ t('easy') }}</button>
                <button :class="{ on: difficulty === 'mixed' }" @click="difficulty = 'mixed'">{{ t('mixed') }}</button>
                <button :class="{ on: difficulty === 'hard' }" @click="difficulty = 'hard'">{{ t('hard') }}</button>
              </div>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="generateQuestions">{{ t('generate') }}</button>
          </div>
        </div>

        <div class="card" v-if="practiceDone">
          <div class="empty">
            <div class="ring" v-html="UI.donut(sessionScore.total ? sessionScore.correct / sessionScore.total : 0, { size: 120, stroke: 11, color: 'var(--ok)' })"></div>
            <div class="bold">{{ t('finished') }}</div>
            <div class="small">{{ t('scoreLabel') }}: {{ sessionScore.correct }} / {{ sessionScore.total }}</div>
            <button class="btn primary mt-12" @click="generateQuestions">{{ t('again') }}</button>
          </div>
        </div>

        <div class="card" v-else-if="currentQuestion">
          <div class="between mb-8">
            <div class="chip accent">{{ t('question') }} {{ qIndex + 1 }} {{ t('of') }} {{ questions.length }}</div>
            <div class="small faint">{{ conceptName(selectedConcept) }}</div>
          </div>
          <div class="bold mb-16" style="font-size:15px">{{ lang === 'zh' ? currentQuestion.zh : currentQuestion.en }}</div>
          <div v-if="currentQuestion.type === 'mcq'">
            <div class="option" v-for="(opt, i) in currentQuestion.options" :key="i"
                 :class="{ on: selectedAnswer === i && !checkResult, correct: checkResult && i === currentQuestion.answer, wrong: checkResult && selectedAnswer === i && !checkResult.correct }"
                 @click="chooseAnswer(i)">
              <span class="key">{{ String.fromCharCode(65 + i) }}</span>
              <span>{{ opt }}</span>
            </div>
          </div>
          <div v-else>
            <input class="input mono" v-model="selectedAnswer" :placeholder="currentQuestion.type === 'fill' ? ':' : 'solve(...)'" />
          </div>
          <div class="row mt-12" v-if="!checkResult">
            <button class="btn primary" @click="checkAnswer" :disabled="selectedAnswer === null && currentQuestion.type === 'mcq'">{{ t('check') }}</button>
          </div>
          <div v-else>
            <div class="row mt-12">
              <span class="chip" :class="checkResult.correct ? 'ok' : 'danger'">{{ checkResult.correct ? t('correct') : t('wrong') }}</span>
              <span class="small faint">{{ t('masteryUp') }}: {{ Math.round(checkResult.mastery_before * 100) }}% → {{ Math.round(checkResult.mastery_after * 100) }}%</span>
            </div>
            <div class="explain">{{ lang === 'zh' ? checkResult.explain_zh : checkResult.explain_en }}</div>
            <button class="btn primary mt-12" @click="nextQuestion">{{ t('next') }}</button>
          </div>
        </div>
        <div class="card" v-else>
          <div class="empty"><div class="big">◎</div><div>{{ t('noQuestions') }}</div></div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('analyses') }}</div>
            <div class="empty" v-if="!analysisHistory.length">
              <div class="big">◷</div><div class="small">{{ t('noHistory') }}</div>
            </div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in analysisHistory" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.created_at) }} · {{ t('lastScore') }} {{ h.payload.score }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('attempts') }}</div>
            <div class="empty" v-if="!attemptHistory.length">
              <div class="big">◎</div><div class="small">{{ t('noHistory') }}</div>
            </div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in attemptHistory" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.created_at) }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ conceptName(h.payload.concept) }} · <span :class="h.payload.correct ? 'ok-text' : 'danger-text'">{{ h.payload.correct ? t('correct') : t('wrong') }}</span></div>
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
              <dt>{{ t('createdAt') }}</dt><dd>{{ user.created_at }}</dd>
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
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('dangerZone') }}</div>
            <button class="btn danger" @click="resetProgress">{{ t('resetProgress') }}</button>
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
            <thead><tr><th>{{ t('user') }}</th><th>{{ t('role') }}</th><th>{{ t('active') }}</th><th>{{ t('createdAt') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="u in users" :key="u.id">
                <td><div class="user-cell"><div class="user-avatar">{{ initials(u.display_name) }}</div><div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div></div></td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right"><div class="actions">
                  <button class="btn sm ghost" @click="toggleActive(u)">{{ u.active ? t('inactive') : t('active') }}</button>
                  <button class="btn sm ghost" @click="resetUserPassword(u)">{{ t('resetPwd') }}</button>
                  <button class="btn sm danger" @click="deleteUser(u)">{{ t('deleteUser') }}</button>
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
            <button class="btn sm" @click="exportAudit">{{ t('exportCsv') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('action') }}</th><th>{{ t('detail') }}</th></tr></thead>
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
      </section>
    </main>
  </div>
</div>
`,
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载到 #app
})();                                                                             // IIFE 结束
