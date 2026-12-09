// app.js —— “个性化习题生成器”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换中文）；
// 2. 页面：练习（生成器 + 自适应答题器 + 结果）、学习进度、复习计划、历史、设置、管理端；
// 3. 数据流：生成会话 → 逐题提交 → 后端用 IRT 更新 θ 并返回下一题 → 答完显示 θ 曲线与掌握度；
// 4. 所有请求走 UI.request（自动附带令牌、统一错误处理、401 回登录页），图表用 UI 的 SVG 工具。

(function () {                                                                   // IIFE：隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 需要的 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navPractice: "Adaptive practice",
            navLearn: "Learning",
            navProgress: "Progress",  // 学生端导航
            navReview: "Review plan",
            navHistory: "History",
            navBank: "Item bank",          // 更多导航
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navSettings: "Settings",  // 管理端
            practiceTitle: "Adaptive practice",
            practiceSub: "Pick a chapter and difficulty. The engine estimates your ability θ and serves the next item at the information-optimal difficulty.",  // 页面说明
            chapter: "Chapter",
            allChapters: "All chapters",
            questionTypes: "Question types",
            difficulty: "Difficulty",  // 生成器字段
            easy: "Easy",
            mixed: "Mixed",
            hard: "Hard",
            count: "Questions per set",
            generate: "Generate a set",
            generating: "Preparing…",  // 生成器控件
            targetRate: "Target success rate",
            thetaNow: "Current ability θ",  // 生成器说明
            chapterHint: "Click a chapter card to preselect it.",
            noChapter: "No chapter selected",  // 章节卡
            mastery: "Mastery",
            attempts: "Attempts",
            correctRate: "Accuracy",
            bankSize: "Templates",  // 章节卡字段
            question: "Question",
            of: "of",
            type: "Type",
            points: "Points",
            level: "IRT difficulty b",  // 题面信息
            predicted: "Predicted success",
            info: "Information",  // 题面信息
            chooseOne: "Choose one option",
            yourAnswer: "Your answer",
            codeHint: "Type a single Python expression",  // 作答区
            submit: "Submit answer",
            submitting: "Grading…",
            skip: "Skip",
            next: "Next question",
            finish: "See results",  // 作答按钮
            correct: "Correct",
            wrong: "Not yet",
            expected: "Expected answer",
            explanation: "Explanation",  // 判分结果
            thetaBefore: "θ before",
            thetaAfter: "θ after",
            masteryBefore: "Mastery",
            masteryAfter: "Mastery after",  // 结果字段
            whyNext: "Why the next question changed",
            nextDifficulty: "Next item difficulty",  // 选题解释
            progressBar: "Question {a} of {b}",  // 进度
            resultTitle: "Set finished",
            resultSub: "Your ability curve shows how each answer moved the estimate.",  // 结果页
            thetaCurve: "Ability θ after each question",
            difficultyCurve: "Difficulty of served items",  // 结果图
            perQuestion: "Per-question review",
            totalCorrect: "Correct",
            accuracy: "Accuracy",
            thetaStart: "θ start",
            thetaEnd: "θ end",  // 结果统计
            again: "Generate another set",
            goProgress: "Open progress",  // 结果按钮
            progressTitle: "Learning progress",
            progressSub: "Ability θ and mastery per chapter, plus your cumulative accuracy curve.",  // 进度页
            overall: "Overall",
            avgTheta: "Average θ",
            avgMastery: "Average mastery",
            totalAttempts: "Answers",  // 进度统计
            accuracyCurve: "Cumulative accuracy",
            chapterMastery: "Mastery per chapter",
            chapterTheta: "θ per chapter",  // 进度图
            recommend: "Recommended next",
            recent: "Recent answers",  // 进度页
            noProgress: "Answer a few questions to see your curve.",  // 空状态
            reviewTitle: "Spaced repetition plan",
            reviewSub: "SM-2 schedules each knowledge point by how well you recalled it.",  // 复习页
            dueToday: "Due today",
            topic: "Knowledge point",
            interval: "Interval (days)",
            ease: "Ease factor",
            reps: "Streak",  // 复习字段
            dueDate: "Next review",
            daysLeft: "Days left",
            status: "Status",  // 复习字段
            due: "Due now",
            scheduled: "Scheduled",
            noReview: "No review cards yet — answer a question first.",  // 复习状态
            historyTitle: "Answer history",
            historySub: "Every graded answer is stored for this account.",  // 历史
            noHistory: "No answers yet.",
            delete: "Delete",
            deleted: "Deleted",  // 历史操作
            bankTitle: "Item bank statistics",
            bankSub: "Template catalogue with empirical p-values computed from real answers.",  // 题库
            template: "Template",
            pValue: "p-value",
            empiricalB: "Empirical b",
            answers: "Answers",  // 题库字段
            byChapter: "Templates per chapter",
            byType: "Templates per type",
            difficultyHist: "Difficulty distribution",  // 题库图
            noBank: "No attempts recorded yet; p-values appear after students answer.",  // 题库空
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",  // 设置
            account: "Account",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",  // 改密
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",  // 改密结果
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",  // 偏好
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",  // 反馈
            methodTitle: "AI methods used",
            about: "About this build",  // 方法
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",  // 用户管理
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Student",  // 用户字段
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",  // 用户操作
            userCreated: "User created",
            saved: "Saved",  // 提示
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",  // 审计
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",  // 审计字段
            adminStats: "Analytics",
            adminStatsSub: "Usage, accounts and recent activity.",  // 统计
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
            createAccount: "Create an account",  // 认证
            authTitle: "The next question is always at the edge of what you can do.",
            authSub: "Item response theory estimates your ability, picks the most informative item, and schedules review with SM-2.",  // 登录页
            authPoint1: "2PL IRT ability estimation with visible θ",
            authPoint2: "Fisher-information item selection",
            authPoint3: "SM-2 spaced repetition across five chapters",  // 卖点
            username: "Username",
            password: "Password",
            pleaseWait: "Please wait…",
            demoAccounts: "Demo accounts",
            demoHint: "admin / Admin@2026 · student / Student@2026",  // 表单
            haveAccount: "Already have an account?",
            noAccount: "New here?",
            offline: "Offline · local computation",
            online: "Online",
            port: "Port",
            signOut: "Sign out",  // 页脚
            welcomeUser: "Signed in as",
            createdAt: "Created",
            guestNote: "Sign in to save progress",  // 其它
            needChapter: "Pick a chapter first.",
            chooseType: "Select at least one question type.",  // 校验
            readyTitle: "Ready when you are",
            readyHint: "Choose chapter, types and difficulty, then generate a set of questions.",  // 空状态
            irtTitle: "How the difficulty adapts",
            irt1: "Each item has a difficulty b and a discrimination a.",
            irt2: "Your ability θ is updated after every answer.",
            irt3: "The next item maximises Fisher information at the new θ.",  // 说明
            unitPoints: "pt",   // 分值单位
            selectOption: "Select an option first.",  // 校验
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navPractice: "自适应练习",
            navLearn: "学习",
            navProgress: "学习进度",
            navReview: "复习计划",
            navHistory: "历史记录",
            navBank: "题库统计",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navSettings: "设置",
            practiceTitle: "自适应练习",
            practiceSub: "选择章节与难度。系统用 IRT 估计你的能力 θ，并在信息量最优的难度上出下一题。",
            chapter: "章节",
            allChapters: "全部章节",
            questionTypes: "题型",
            difficulty: "难度",
            easy: "简单",
            mixed: "混合",
            hard: "困难",
            count: "每组题量",
            generate: "生成一组题目",
            generating: "准备中…",
            targetRate: "目标正确率",
            thetaNow: "当前能力 θ",
            chapterHint: "点击章节卡片即可预选。",
            noChapter: "尚未选择章节",
            mastery: "掌握度",
            attempts: "作答次数",
            correctRate: "正确率",
            bankSize: "模板数",
            question: "第",
            of: "题，共",
            type: "题型",
            points: "分值",
            level: "IRT 难度 b",
            predicted: "预测正确率",
            info: "信息量",
            chooseOne: "请选择一个选项",
            yourAnswer: "你的答案",
            codeHint: "输入一条 Python 表达式",
            submit: "提交答案",
            submitting: "判分中…",
            skip: "跳过",
            next: "下一题",
            finish: "查看结果",
            correct: "回答正确",
            wrong: "还不对",
            expected: "标准答案",
            explanation: "解析",
            thetaBefore: "作答前 θ",
            thetaAfter: "作答后 θ",
            masteryBefore: "掌握度",
            masteryAfter: "作答后掌握度",
            whyNext: "下一题为什么这样变",
            nextDifficulty: "下一题难度",
            progressBar: "第 {a} 题，共 {b} 题",
            resultTitle: "本组练习完成",
            resultSub: "能力曲线显示了每次作答如何改变 θ 的估计。",
            thetaCurve: "每题后的能力 θ",
            difficultyCurve: "出题难度",
            perQuestion: "逐题回顾",
            totalCorrect: "答对",
            accuracy: "正确率",
            thetaStart: "起始 θ",
            thetaEnd: "结束 θ",
            again: "再来一组",
            goProgress: "查看学习进度",
            progressTitle: "学习进度",
            progressSub: "每章的能力 θ 与掌握度，以及累计正确率曲线。",
            overall: "总体",
            avgTheta: "平均 θ",
            avgMastery: "平均掌握度",
            totalAttempts: "作答次数",
            accuracyCurve: "累计正确率",
            chapterMastery: "各章掌握度",
            chapterTheta: "各章 θ",
            recommend: "推荐下一章",
            recent: "最近作答",
            noProgress: "先做几道题，曲线就会出现。",
            reviewTitle: "间隔复习计划",
            reviewSub: "SM-2 按你回忆得如何来安排每个知识点的下次复习。",
            dueToday: "今日到期",
            topic: "知识点",
            interval: "间隔（天）",
            ease: "易度因子",
            reps: "连续记住",
            dueDate: "下次复习",
            daysLeft: "剩余天数",
            status: "状态",
            due: "现在复习",
            scheduled: "已排期",
            noReview: "还没有复习卡——先做一道题。",
            historyTitle: "作答历史",
            historySub: "每一次判分都会保存在当前账号下。",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            bankTitle: "题库统计",
            bankSub: "模板清单，以及由真实作答计算出的经验难度 p 值。",
            template: "模板",
            pValue: "p 值",
            empiricalB: "经验 b",
            answers: "作答数",
            byChapter: "各章模板数",
            byType: "各题型模板数",
            difficultyHist: "难度分布",
            noBank: "还没有作答记录，学生答题后 p 值才会出现。",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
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
            saved: "已保存",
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
            authTitle: "下一道题，永远在你能力的边缘。",
            authSub: "项目反应理论估计你的能力，挑信息量最大的题，并用 SM-2 安排复习。",
            authPoint1: "2PL IRT 能力估计，θ 全程可见",
            authPoint2: "Fisher 信息量选题",
            authPoint3: "覆盖五章的 SM-2 间隔重复",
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
            welcomeUser: "当前登录",
            createdAt: "创建于",
            guestNote: "登录后可保存进度",
            needChapter: "请先选择章节。",
            chooseType: "请至少选择一种题型。",
            readyTitle: "随时可以开始",
            readyHint: "选择章节、题型与难度，然后生成一组题目。",
            irtTitle: "难度是如何自适应变化的",
            irt1: "每道题有难度 b 与区分度 a。",
            irt2: "每次作答后更新能力 θ。",
            irt3: "下一题在新的 θ 上最大化 Fisher 信息量。",
            unitPoints: "分",
            selectOption: "请先选择一个选项。",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Personalized Exercise Generator",
                name_zh: "个性化习题生成器",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17833,
                version: "1.0.0",
                accent: "#f59e0b",
                accent2: "#22d3a6"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 用户
            const page = ref("practice");                                               // 当前页面
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 章节 / 生成器
            const chapters = ref([]);                                                   // 章节列表
            const types = ref([]);                                                      // 题型列表
            const totalItems = ref(0);                                                  // 模板总数
            const form = reactive({
                chapter: "nn_basics",
                types: ["mcq", "fill", "coding"],
                difficulty: "mixed",
                count: 5
            });  // 生成器表单

            // ---------------- 会话 / 答题器
            const session = ref(null);                                                  // 会话信息（id、total、theta…）
            const question = ref(null);                                                 // 当前题目
            const picked = ref(null);                                                   // 选择题选中下标
            const answerText = ref("");                                                 // 填空/编程答案
            const grading = ref(false);                                                 // 判分中
            const result = ref(null);                                                   // 判分结果
            const summary = ref(null);                                                  // 会话总结
            const busy = ref(false);                                                    // 生成中

            // ---------------- 进度 / 复习 / 历史 / 管理
            const progressData = ref(null);                                             // 学习进度
            const reviewData = ref(null);                                               // 复习计划
            const bankData = ref(null);                                                 // 题库统计
            const history = ref([]);                                                    // 作答历史
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                     // 按语言
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    practice: "practiceTitle", progress: "progressTitle", review: "reviewTitle",  // 学生端
                    history: "historyTitle", bank: "bankTitle", settings: "settingsTitle",        // 其它
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };               // 管理端
                return t(map[page.value] || "practiceTitle");                                          // 返回
            });
            const navGroups = computed(function () {                                    // 侧边栏
                const groups = [{                                                         // 学生端
                    label: t("navLearn"),
                    items: [
                        {id: "practice", icon: "◎", key: "navPractice"},                    // 练习
                        {id: "progress", icon: "◔", key: "navProgress"},                    // 进度
                        {id: "review", icon: "↻", key: "navReview"},                        // 复习
                        {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                    ],
                }];
                if (isAdmin.value) {                                                      // 管理员
                    groups.push({
                        label: t("navAdmin"),
                        items: [
                            {id: "bank", icon: "▤", key: "navBank"},                          // 题库
                            {id: "users", icon: "☷", key: "navUsers"},                        // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                        // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                        // 统计
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const chapterMeta = computed(function () {                                  // 当前章节元信息
                return chapters.value.find(function (c) {
                    return c.id === form.chapter;
                }) || null;  // 查找
            });
            const progressPct = computed(function () {                                  // 答题进度百分比
                if (!session.value || !result.value) {
                    return 0;
                }                         // 未开始
                return Math.round(((result.value.progress.index) / session.value.total) * 100);  // 计算
            });
            const thetaSeries = computed(function () {                                  // θ 曲线数值
                if (!summary.value) {
                    return [];
                }                                        // 无总结
                return summary.value.theta_curve;                                          // 直接返回
            });
            const thetaChart = computed(function () {                                    // θ 折线图
                if (!thetaSeries.value.length) {
                    return "";
                }                              // 空
                const labels = thetaSeries.value.map(function (_v, i) {                     // 标签
                    return i === 0 ? "start" : "Q" + i;                                      // 起点与题号
                });
                return UI.lineChart(thetaSeries.value, {width: 640, height: 210, labels: labels, decimals: 2});  // 画图
            });
            const difficultyChart = computed(function () {                               // 出题难度柱状图
                if (!summary.value) {
                    return "";
                }                                          // 空
                const items = summary.value.difficulty_curve.map(function (b, i) {           // 转数据
                    return {label: "Q" + (i + 1), value: b + 2};                             // +2 让负数也能画柱
                });
                return UI.barChart(items, {width: 640, height: 190});                       // 画图
            });
            const accuracyChart = computed(function () {                                  // 累计正确率曲线
                if (!progressData.value || !progressData.value.accuracy_curve.length) {
                    return "";
                }  // 空
                const pts = progressData.value.accuracy_curve.map(function (c) {
                    return c.value;
                });    // 数值
                return UI.lineChart(pts, {width: 640, height: 200, decimals: 0});                     // 画图
            });
            const bankChapterChart = computed(function () {                                // 题库：各章模板数
                if (!bankData.value) {
                    return "";
                }                                           // 空
                const items = bankData.value.by_chapter.map(function (c) {                     // 转数据
                    return {label: lang.value === "zh" ? c.zh : c.en, value: c.templates};      // 标签与数值
                });
                return UI.barChart(items, {width: 640, height: 190});                        // 画图
            });
            const bankTypeChart = computed(function () {                                     // 题库：各题型模板数
                if (!bankData.value) {
                    return "";
                }                                            // 空
                const items = bankData.value.by_type.map(function (c) {                        // 转数据
                    return {label: lang.value === "zh" ? c.zh : c.en, value: c.templates};      // 标签与数值
                });
                return UI.barChart(items, {width: 640, height: 190});                         // 画图
            });
            const bankDiffChart = computed(function () {                                     // 题库：难度分布
                if (!bankData.value) {
                    return "";
                }                                             // 空
                return UI.barChart(bankData.value.difficulty_hist, {width: 640, height: 180}); // 画图
            });

            // ---------------- 通用方法
            function toggleLang() {                                                           // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                                  // 取反
                UI.setLang(lang.value);                                                          // 记住
                document.documentElement.setAttribute("lang", lang.value);                        // 更新 html
            }

            function toggleTheme() {                                                           // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                          // 取反
                UI.setTheme(theme.value);                                                          // 应用
            }

            function go(target) {                                                               // 页面跳转
                page.value = target;                                                              // 设置页面
                if (target === "progress") {
                    loadProgress();
                }                                     // 进度
                if (target === "review") {
                    loadReview();
                }                                          // 复习
                if (target === "history") {
                    loadHistory();
                }                                       // 历史
                if (target === "bank") {
                    loadBank();
                }                                             // 题库
                if (target === "users") {
                    loadUsers();
                }                                           // 用户
                if (target === "audit") {
                    loadAudit();
                }                                           // 审计
                if (target === "stats") {
                    loadStats();
                }                                           // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                                    // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                                // 头像首字母
            function typeName(id) {                                                              // 题型显示名
                const found = types.value.find(function (x) {
                    return x.id === id;
                });               // 查找
                return found ? (lang.value === "zh" ? found.zh : found.en) : id;                    // 返回
            }

            function toggleType(id) {                                                            // 切换题型勾选
                const i = form.types.indexOf(id);                                                  // 下标
                if (i >= 0) {
                    form.types.splice(i, 1);
                } else {
                    form.types.push(id);
                }               // 增删
            }

            function pickChapter(id) {                                                           // 选择章节
                form.chapter = id;                                                                 // 写入表单
                UI.toast(localText("Chapter selected", "已选择章节"), "ok");                        // 提示
            }

            // ---------------- 认证
            async function submitAuth() {                                                        // 登录/注册
                if (!authForm.username.trim() || authForm.password.length < 6) {                    // 校验
                    UI.toast("username required, password >= 6 chars", "warn");                       // 提示
                    return;                                                                           // 中断
                }
                authBusy.value = true;                                                              // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                            // 登录体
                        ? {username: authForm.username, password: authForm.password}                    // 两字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                             // 请求
                    UI.setToken(data.token);                                                            // 保存令牌
                    user.value = data.user;                                                             // 保存用户
                    page.value = "practice";                                                            // 进入练习
                    UI.toast(t("welcomeBack"), "ok");                                                   // 提示
                    await loadChapters();                                                               // 加载章节
                } catch (e) {
                    UI.toast(e.message, "error");                                                       // 错误
                } finally {
                    authBusy.value = false;                                                             // 解除忙碌
                }
            }

            async function logout() {                                                               // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                                      // 清令牌
                user.value = null;                                                                    // 清用户
                session.value = null;
                question.value = null;
                result.value = null;
                summary.value = null; // 清练习
                page.value = "practice";                                                              // 回练习
            }

            function handleUnauthorized() {                                                         // 401
                user.value = null;                                                                    // 回登录页
                UI.toast("Session expired, please sign in again", "warn");                            // 提示
            }

            // ---------------- 章节与生成
            async function loadChapters() {                                                          // 拉章节
                try {
                    const data = await UI.get("/api/engine/chapters");                                    // 请求
                    chapters.value = data.chapters;                                                       // 章节
                    types.value = data.types;                                                             // 题型
                    totalItems.value = data.total_items;                                                   // 模板总数
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                           // 错误
            }

            async function generate() {                                                              // 生成一组题
                if (!form.chapter) {
                    UI.toast(t("needChapter"), "warn");
                    return;
                }                       // 校验章节
                if (!form.types.length) {
                    UI.toast(t("chooseType"), "warn");
                    return;
                }                    // 校验题型
                busy.value = true;                                                                        // 忙碌
                result.value = null;                                                                      // 清旧结果
                summary.value = null;                                                                     // 清旧总结
                try {
                    const data = await UI.post("/api/engine/generate", {                                    // 请求
                        chapter: form.chapter, types: form.types, difficulty: form.difficulty, count: form.count,  // 参数
                    });
                    session.value = {                                                                       // 保存会话
                        id: data.session_id, total: data.total, theta: data.theta,                             // 基本字段
                        chapter_en: data.chapter_en, chapter_zh: data.chapter_zh,                              // 章节名
                        difficulty: data.difficulty, target: data.target,                                      // 难度与目标
                        explain_en: data.explain_en, explain_zh: data.explain_zh,                               // 选题解释
                    };
                    question.value = data.question;                                                          // 第一题
                    picked.value = null;                                                                     // 清选择
                    answerText.value = "";                                                                    // 清输入
                    UI.toast(localText("Set generated", "已生成题目"), "ok");                                  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                                            // 错误
                } finally {
                    busy.value = false;                                                                      // 解除忙碌
                }
            }

            function chooseOption(i) {                                                                   // 选择选项
                if (result.value) {
                    return;
                }                                                              // 已判分则锁定
                picked.value = i;                                                                          // 记录
            }

            async function submitAnswer() {                                                              // 提交答案
                if (!question.value || grading.value) {
                    return;
                }                                           // 无题或忙碌
                let payload;                                                                                // 答案
                if (question.value.type === "mcq") {                                                        // 选择题
                    if (picked.value === null) {
                        UI.toast(t("selectOption"), "warn");
                        return;
                    }                // 未选择
                    payload = picked.value;                                                                    // 下标
                } else {
                    if (!String(answerText.value).trim()) {
                        UI.toast(t("yourAnswer"), "warn");
                        return;
                    }       // 未填写
                    payload = String(answerText.value).trim();                                                 // 文本
                }
                grading.value = true;                                                                        // 忙碌
                try {
                    const data = await UI.post("/api/engine/check", {                                          // 请求判分
                        session_id: session.value.id, qid: question.value.qid, answer: payload,                   // 参数
                    });
                    result.value = data;                                                                        // 保存结果
                    summary.value = data.summary;                                                               // 实时总结
                    if (data.finished) {
                        UI.toast(t("resultTitle"), "ok");
                    }                                     // 结束提示
                    await loadChapters();                                                                        // 刷新掌握度
                } catch (e) {
                    UI.toast(e.message, "error");                                                               // 错误
                } finally {
                    grading.value = false;                                                                      // 解除忙碌
                }
            }

            function nextQuestion() {                                                                      // 进入下一题
                if (!result.value) {
                    return;
                }                                                                // 无结果
                if (result.value.next) {                                                                      // 有下一题
                    question.value = result.value.next;                                                          // 替换题目
                    picked.value = null;                                                                         // 清选择
                    answerText.value = "";                                                                       // 清输入
                    result.value = null;                                                                         // 清结果
                } else {                                                                                       // 已结束
                    question.value = null;                                                                       // 隐藏题面
                }
            }

            function resetSession() {                                                                       // 放弃当前组
                session.value = null;
                question.value = null;
                result.value = null;
                picked.value = null;          // 清空
                answerText.value = "";                                                                         // 清输入
            }

            // ---------------- 进度 / 复习 / 历史
            async function loadProgress() {                                                                  // 学习进度
                try {
                    progressData.value = await UI.get("/api/engine/progress");
                }                              // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
            }

            async function loadReview() {                                                                    // 复习计划
                try {
                    reviewData.value = await UI.get("/api/engine/review");
                }                                  // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                     // 错误
            }

            async function loadHistory() {                                                                    // 作答历史
                try {
                    history.value = await UI.get("/api/records?kind=exercise_attempt");
                }                      // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                      // 错误
            }

            async function deleteRecord(item) {                                                               // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");                    // 确认
                if (!ok) {
                    return;
                }                                                                             // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                                       // 删除
                    history.value = history.value.filter(function (h) {
                        return h.id !== item.id;
                    });               // 本地移除
                    UI.toast(t("deleted"), "ok");                                                                  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                    // 错误
            }

            async function loadBank() {                                                                       // 题库统计
                try {
                    bankData.value = await UI.get("/api/engine/bank");
                }                                       // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误（非管理员会 403）
            }

            // ---------------- 设置
            async function updatePassword() {                                                                   // 修改密码
                if (pwdForm.new_password.length < 6) {
                    UI.toast(t("newPassword"), "warn");
                    return;
                }              // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                                      // 请求
                    UI.setToken(data.token);                                                                        // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                                            // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            async function submitFeedback() {                                                                    // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});           // 请求
                    feedback.comment = "";                                                                           // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                                          // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                                    // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                                            // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                        // 错误
            }

            async function createUser() {                                                                          // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};                      // 暂存
                const id = await UI.modal({                                                                          // 弹窗
                    title: t("createUser"),                                                                            // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                                             // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                                             // 确认
                            onClick: function (box) {                                                                      // 读取
                                payload.username = box.querySelector("#cu-name").value;                                      // 用户名
                                payload.password = box.querySelector("#cu-pass").value;                                      // 密码
                                payload.display_name = box.querySelector("#cu-display").value;                               // 显示名
                                payload.role = box.querySelector("#cu-role").value;                                          // 角色
                            },
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                                          // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                                        // 请求
                    UI.toast(t("userCreated"), "ok");                                                                   // 提示
                    await loadUsers();                                                                                  // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                         // 错误
            }

            async function toggleActive(u) {                                                                        // 启用/停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});                                   // 请求
                    await loadUsers();                                                                                   // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                          // 错误
            }

            async function resetUserPassword(u) {                                                                    // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                                     // 输入
                if (!value) {
                    return;
                }                                                                                 // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});                            // 请求
                    UI.toast(t("saved"), "ok");                                                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                           // 错误
            }

            async function deleteUser(u) {                                                                            // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                                        // 确认
                if (!ok) {
                    return;
                }                                                                                    // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                                             // 请求
                    await loadUsers();                                                                                    // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                           // 错误
            }

            async function loadAudit() {                                                                              // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                                        // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                             // 错误
            }

            async function exportAudit() {                                                                            // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                                                        // 二进制
                    const url = URL.createObjectURL(blob);                                                                  // 临时地址
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();               // 下载
                    URL.revokeObjectURL(url);                                                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                              // 错误
            }

            async function loadStats() {                                                                                // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                               // 错误
            }

            function actionBars() {                                                                                     // 动作分布图
                if (!stats.value) {
                    return "";
                }                                                                          // 空
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                                                    // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                                               // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                                                    // 401 回调
                UI.setTheme(theme.value);                                                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                                                  // 语言
                try {
                    const m = await UI.get("/api/meta");                                                                     // 元信息
                    meta.value = m;                                                                                           // 保存
                    document.title = localText(m.name_en, m.name_zh);                                                         // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#f59e0b");                            // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#22d3a6");                          // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));                          // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                                        // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                                // 校验
                        user.value = me.user;                                                                                    // 保存用户
                        await loadChapters();                                                                                    // 章节
                    } catch (e) {
                        UI.setToken("");
                    }                                                                           // 失效清除
                }
            });

            function hexToSoft(hex) {                                                                                      // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                                              // 匹配
                if (!m) {
                    return "rgba(245,158,11,0.14)";
                }                                                                  // 默认
                const n = parseInt(m[1], 16);                                                                                // 数值
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                                                  // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                                                           // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                chapters, types, totalItems, form, session, question, picked, answerText,              // 练习
                grading, result, summary, busy,                                                          // 练习
                progressData, reviewData, bankData, history, users, userStats, audit, stats,             // 数据
                pwdForm, feedback,                                                                       // 设置
                isAdmin, pageTitle, navGroups, chapterMeta, progressPct,                                  // 计算属性
                thetaChart, difficultyChart, accuracyChart, bankChapterChart, bankTypeChart, bankDiffChart,  // 图表
                toggleLang, toggleTheme, go, initials, typeName, toggleType, pickChapter,                  // 工具
                submitAuth, logout, loadChapters, generate, chooseOption, submitAnswer, nextQuestion,       // 练习方法
                resetSession, loadProgress, loadReview, loadHistory, deleteRecord, loadBank,                // 数据方法
                updatePassword, submitFeedback,                                                             // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                          // 用户管理
                loadAudit, exportAudit, loadStats, actionBars,                                               // 审计 / 统计
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">EX</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 03</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('thetaCurve') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('irtTitle') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('reviewTitle') }}</span></div></div>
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
      <div class="brand-mark">EX</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 03 · IRT + SM-2</div>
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
      <span class="chip">{{ totalItems }} {{ t('bankSize') }}</span>
      <span class="chip">{{ t('welcomeUser') }} {{ user.username }}</span>
      <button class="btn sm ghost" @click="toggleLang" :title="t('language')">{{ lang === 'en' ? '中文' : 'EN' }}</button>
      <button class="icon-btn" @click="toggleTheme" :title="t('theme')">{{ theme === 'dark' ? '☀' : '☾' }}</button>
    </header>

    <main class="content">
      <!-- ================= 练习 ================= -->
      <section v-if="page === 'practice'" class="fade-in">
        <div class="page-head"><h2>{{ t('practiceTitle') }}</h2><p>{{ t('practiceSub') }}</p></div>

        <!-- 生成器面板 -->
        <div class="card mb-16 generator">
          <div class="gen-row">
            <div class="field" style="margin:0;min-width:210px">
              <label class="label">{{ t('chapter') }}</label>
              <select class="select" v-model="form.chapter">
                <option v-for="c in chapters" :key="c.id" :value="c.id">{{ lang === 'zh' ? c.zh : c.en }}</option>
              </select>
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('questionTypes') }}</label>
              <div class="seg">
                <button v-for="ty in types" :key="ty.id" :class="{ on: form.types.indexOf(ty.id) >= 0 }" @click="toggleType(ty.id)">{{ lang === 'zh' ? ty.zh : ty.en }}</button>
              </div>
            </div>
            <div class="field" style="margin:0">
              <label class="label">{{ t('difficulty') }}</label>
              <div class="seg">
                <button :class="{ on: form.difficulty === 'easy' }" @click="form.difficulty = 'easy'">{{ t('easy') }}</button>
                <button :class="{ on: form.difficulty === 'mixed' }" @click="form.difficulty = 'mixed'">{{ t('mixed') }}</button>
                <button :class="{ on: form.difficulty === 'hard' }" @click="form.difficulty = 'hard'">{{ t('hard') }}</button>
              </div>
            </div>
            <div class="field" style="margin:0;min-width:110px">
              <label class="label">{{ t('count') }}</label>
              <select class="select" v-model.number="form.count">
                <option :value="3">3</option><option :value="5">5</option><option :value="8">8</option>
              </select>
            </div>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="generate" :disabled="busy">{{ busy ? t('generating') : t('generate') }}</button>
            <button class="btn ghost" v-if="session" @click="resetSession">{{ t('skip') }}</button>
          </div>
          <div class="tiny faint mt-8" v-if="chapterMeta">
            {{ t('thetaNow') }}: {{ session ? session.theta : chapterMeta.theta }} ·
            {{ t('mastery') }}: {{ Math.round(chapterMeta.mastery * 100) }}% ·
            {{ t('targetRate') }}: {{ Math.round((form.difficulty === 'easy' ? 0.85 : (form.difficulty === 'hard' ? 0.55 : 0.7)) * 100) }}%
          </div>
        </div>

        <!-- 结果页 -->
        <div v-if="summary && result && result.finished" class="fade-in">
          <div class="card mb-16">
            <div class="between mb-8">
              <div class="card-title">{{ t('resultTitle') }}</div>
              <span class="chip ok">{{ t('accuracy') }} {{ Math.round(summary.accuracy * 100) }}%</span>
            </div>
            <div class="small faint mb-16">{{ t('resultSub') }}</div>
            <div class="grid cols-4 mb-16">
              <div class="stat"><div class="k">{{ t('totalCorrect') }}</div><div class="v">{{ summary.correct }} / {{ summary.answered }}</div></div>
              <div class="stat"><div class="k">{{ t('thetaStart') }}</div><div class="v">{{ summary.theta_start }}</div></div>
              <div class="stat"><div class="k">{{ t('thetaEnd') }}</div><div class="v">{{ summary.theta_end }}</div></div>
              <div class="stat"><div class="k">{{ t('mastery') }}</div><div class="v">{{ Math.round(result.mastery_after * 100) }}%</div></div>
            </div>
            <div class="card-title mb-8">{{ t('thetaCurve') }}</div>
            <div v-html="thetaChart"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('difficultyCurve') }}</div>
            <div v-html="difficultyChart"></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('perQuestion') }}</div>
            <table class="table">
              <thead><tr><th>#</th><th>{{ t('type') }}</th><th>{{ t('level') }}</th><th>{{ t('predicted') }}</th><th>{{ t('thetaAfter') }}</th><th></th></tr></thead>
              <tbody>
                <tr v-for="it in summary.items" :key="it.index">
                  <td class="mono">{{ it.index }}</td>
                  <td class="small">{{ typeName(it.type) }}</td>
                  <td class="mono small">{{ it.b }}</td>
                  <td class="mono small">{{ Math.round(it.predicted * 100) }}%</td>
                  <td class="mono small">{{ it.theta_after }}</td>
                  <td><span class="chip" :class="it.correct ? 'ok' : 'danger'">{{ it.correct ? t('correct') : t('wrong') }}</span></td>
                </tr>
              </tbody>
            </table>
            <div class="row mt-16">
              <button class="btn primary" @click="generate">{{ t('again') }}</button>
              <button class="btn" @click="go('progress')">{{ t('goProgress') }}</button>
            </div>
          </div>
        </div>

        <!-- 答题器 -->
        <div class="card" v-else-if="question">
          <div class="q-head">
            <div class="chip accent">{{ t('progressBar').replace('{a}', result ? result.progress.index : question.index).replace('{b}', session.total) }}</div>
            <span class="chip">{{ typeName(question.type) }}</span>
            <span class="chip">b = {{ question.b }}</span>
            <span class="chip">a = {{ question.a }}</span>
            <span class="spacer" style="flex:1"></span>
            <span class="tiny faint">{{ t('predicted') }} {{ Math.round(question.predicted * 100) }}% · {{ t('info') }} {{ question.information }}</span>
          </div>
          <div class="bar mb-16"><i :style="{ width: ((result ? result.progress.index : question.index - 1) / session.total * 100) + '%' }"></i></div>

          <div class="stem">{{ lang === 'zh' ? question.stem_zh : question.stem_en }}</div>

          <div v-if="question.type === 'mcq'" class="options">
            <div class="option" v-for="(opt, i) in (lang === 'zh' ? question.options_zh : question.options_en)" :key="i"
                 :class="{ on: picked === i && !result, correct: result && i === result.answer_index, wrong: result && picked === i && !result.correct }"
                 @click="chooseOption(i)">
              <span class="key">{{ String.fromCharCode(65 + i) }}</span>
              <span>{{ opt }}</span>
            </div>
          </div>
          <div v-else-if="question.type === 'fill'">
            <input class="input mono answer-input" v-model="answerText" :disabled="!!result" :placeholder="t('yourAnswer')" @keydown.enter="submitAnswer()" />
            <div class="tiny faint mt-8" v-if="question.unit">{{ question.unit }}</div>
          </div>
          <div v-else>
            <textarea class="code-input" v-model="answerText" :disabled="!!result" spellcheck="false" :placeholder="t('codeHint')"></textarea>
          </div>

          <div class="row wrap mt-16" v-if="!result">
            <button class="btn primary" @click="submitAnswer" :disabled="grading">{{ grading ? t('submitting') : t('submit') }}</button>
            <span class="faint small">{{ t('points') }}: {{ question.points }}</span>
          </div>

          <div v-else class="feedback fade-in">
            <div class="row wrap mb-8">
              <span class="chip" :class="result.correct ? 'ok' : 'danger'">{{ result.correct ? t('correct') : t('wrong') }}</span>
              <span class="chip">{{ t('thetaBefore') }} {{ result.theta_before }} → {{ t('thetaAfter') }} {{ result.theta_after }}</span>
              <span class="chip">{{ t('mastery') }} {{ Math.round(result.mastery_before * 100) }}% → {{ Math.round(result.mastery_after * 100) }}%</span>
              <span class="chip" v-if="result.review">{{ t('dueDate') }} {{ result.review.due }} · {{ result.review.interval }}d</span>
            </div>
            <div class="answer-line"><b>{{ t('expected') }}:</b> <span class="mono">{{ lang === 'zh' ? result.expected_zh : result.expected }}</span></div>
            <div class="explain">{{ lang === 'zh' ? result.explain_zh : result.explain_en }}</div>
            <div class="why" v-if="result.reason_en">
              <div class="bold small mb-8">{{ t('whyNext') }}</div>
              <div class="small muted">{{ lang === 'zh' ? result.reason_zh : result.reason_en }}</div>
            </div>
            <button class="btn primary mt-12" @click="nextQuestion">{{ result.finished ? t('finish') : t('next') }}</button>
          </div>
        </div>

        <!-- 空状态 -->
        <div class="card" v-else>
          <div class="empty">
            <div class="big">◎</div>
            <div class="bold">{{ t('readyTitle') }}</div>
            <div class="small">{{ t('readyHint') }}</div>
            <button class="btn primary mt-16" @click="generate">{{ t('generate') }}</button>
          </div>
        </div>

        <!-- 章节卡 -->
        <div class="grid cols-3 mt-16">
          <div class="card chapter-card" v-for="c in chapters" :key="c.id" :class="{ on: form.chapter === c.id }" @click="pickChapter(c.id)">
            <div class="between">
              <div class="name">{{ lang === 'zh' ? c.zh : c.en }}</div>
              <span class="chip" :class="c.mastery >= 0.7 ? 'ok' : (c.mastery >= 0.45 ? 'warn' : 'danger')">{{ Math.round(c.mastery * 100) }}%</span>
            </div>
            <div class="desc">{{ lang === 'zh' ? c.desc_zh : c.desc_en }}</div>
            <div class="bar"><i :style="{ width: (c.mastery * 100) + '%' }"></i></div>
            <div class="between mt-8">
              <span class="tiny faint">θ {{ c.theta }} · {{ c.attempts }} {{ t('attempts') }}</span>
              <span class="tiny faint">{{ c.topics.length }} topics</span>
            </div>
          </div>
        </div>

        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('irtTitle') }}</div>
          <div class="col small muted">
            <div class="row"><span class="chip accent">1</span>{{ t('irt1') }}</div>
            <div class="row"><span class="chip accent">2</span>{{ t('irt2') }}</div>
            <div class="row"><span class="chip accent">3</span>{{ t('irt3') }}</div>
          </div>
        </div>
      </section>

      <!-- ================= 学习进度 ================= -->
      <section v-if="page === 'progress'" class="fade-in">
        <div class="page-head"><h2>{{ t('progressTitle') }}</h2><p>{{ t('progressSub') }}</p></div>
        <div v-if="progressData">
          <div class="grid cols-4 mb-16">
            <div class="stat"><div class="k">{{ t('avgTheta') }}</div><div class="v">{{ progressData.overall.theta }}</div></div>
            <div class="stat"><div class="k">{{ t('avgMastery') }}</div><div class="v">{{ Math.round(progressData.overall.mastery * 100) }}%</div></div>
            <div class="stat"><div class="k">{{ t('totalAttempts') }}</div><div class="v">{{ progressData.overall.attempts }}</div></div>
            <div class="stat"><div class="k">{{ t('correctRate') }}</div><div class="v">{{ Math.round(progressData.overall.accuracy * 100) }}%</div></div>
          </div>
          <div class="grid side">
            <div class="card">
              <div class="card-title mb-8">{{ t('accuracyCurve') }}</div>
              <div class="empty small" v-if="!progressData.accuracy_curve.length">{{ t('noProgress') }}</div>
              <div v-else v-html="accuracyChart"></div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('chapterMastery') }}</div>
              <div class="meter-row" v-for="c in progressData.chapters" :key="c.id">
                <span class="name">{{ lang === 'zh' ? c.zh : c.en }}</span>
                <div class="bar"><i :style="{ width: (c.mastery * 100) + '%' }"></i></div>
                <span class="val">{{ Math.round(c.mastery * 100) }}%</span>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('chapterTheta') }}</div>
              <div class="theta-row" v-for="c in progressData.chapters" :key="c.id">
                <span class="small">{{ lang === 'zh' ? c.zh : c.en }}</span>
                <span class="mono" :class="c.theta >= 0 ? 'hl' : 'warn-text'">{{ c.theta }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('recommend') }}</div>
              <div class="chip accent">{{ lang === 'zh' ? progressData.recommended_zh : progressData.recommended_en }}</div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('recent') }}</div>
              <div class="small muted" v-for="(r, i) in progressData.recent" :key="i">
                <span :class="r.correct ? 'ok-text' : 'danger-text'">{{ r.correct ? '✓' : '✗' }}</span>
                {{ r.chapter }} · {{ typeName(r.type) }} · θ {{ r.theta }}
                <span class="tiny faint"> {{ UI.fmtDate(r.at) }}</span>
              </div>
              <div class="empty small" v-if="!progressData.recent.length">{{ t('noProgress') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 复习计划 ================= -->
      <section v-if="page === 'review'" class="fade-in">
        <div class="page-head"><h2>{{ t('reviewTitle') }}</h2><p>{{ t('reviewSub') }}</p></div>
        <div class="card flush" v-if="reviewData">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ t('dueToday') }}: {{ reviewData.due_today }} · {{ reviewData.today }}</div>
            <span class="chip">{{ reviewData.cards.length }} cards</span>
          </div>
          <div class="small faint" style="padding:0 16px 12px">{{ lang === 'zh' ? reviewData.explain_zh : reviewData.explain_en }}</div>
          <div class="empty" v-if="!reviewData.cards.length"><div class="big">↻</div><div class="small">{{ t('noReview') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('chapter') }}</th><th>{{ t('topic') }}</th><th>{{ t('interval') }}</th><th>{{ t('ease') }}</th><th>{{ t('reps') }}</th><th>{{ t('dueDate') }}</th><th>{{ t('status') }}</th></tr></thead>
            <tbody>
              <tr v-for="c in reviewData.cards" :key="c.key">
                <td class="small">{{ lang === 'zh' ? c.chapter_zh : c.chapter }}</td>
                <td class="small bold">{{ lang === 'zh' ? c.topic_zh : c.topic }}</td>
                <td class="mono small">{{ c.interval }}</td>
                <td class="mono small">{{ c.ease }}</td>
                <td class="mono small">{{ c.reps }}</td>
                <td class="mono small">{{ c.due }}</td>
                <td><span class="chip" :class="c.status === 'due' ? 'warn' : 'ok'">{{ c.status === 'due' ? t('due') : t('scheduled') }} ({{ c.days_left }}d)</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ history.length }} {{ t('answers') }}</div>
            <button class="btn sm" @click="loadHistory">{{ t('navHistory') }}</button>
          </div>
          <div class="empty" v-if="!history.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('chapter') }}</th><th>{{ t('type') }}</th><th>{{ t('level') }}</th><th>{{ t('thetaAfter') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="h in history" :key="h.id">
                <td class="small faint nowrap">{{ UI.fmtDate(h.created_at) }}</td>
                <td class="small">{{ h.payload.chapter }}</td>
                <td class="small">{{ typeName(h.payload.type) }}</td>
                <td class="mono small">{{ h.payload.b }}</td>
                <td class="mono small">{{ h.payload.theta_after }}</td>
                <td class="right"><div class="actions">
                  <span class="chip" :class="h.payload.correct ? 'ok' : 'danger'">{{ h.payload.correct ? t('correct') : t('wrong') }}</span>
                  <button class="btn sm danger" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 题库统计（管理端） ================= -->
      <section v-if="page === 'bank' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('bankTitle') }}</h2><p>{{ t('bankSub') }}</p></div>
        <div class="grid cols-3 mb-16" v-if="bankData">
          <div class="card"><div class="card-title mb-8">{{ t('byChapter') }}</div><div v-html="bankChapterChart"></div></div>
          <div class="card"><div class="card-title mb-8">{{ t('byType') }}</div><div v-html="bankTypeChart"></div></div>
          <div class="card"><div class="card-title mb-8">{{ t('difficultyHist') }}</div><div v-html="bankDiffChart"></div></div>
        </div>
        <div class="card flush" v-if="bankData">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ bankData.total_templates }} {{ t('bankSize') }}</div>
            <span class="chip">{{ bankData.attempts }} {{ t('answers') }}</span>
          </div>
          <div class="small faint" style="padding:0 16px 12px" v-if="!bankData.attempts">{{ t('noBank') }}</div>
          <table class="table">
            <thead><tr><th>{{ t('template') }}</th><th>{{ t('chapter') }}</th><th>{{ t('type') }}</th><th>b</th><th>a</th><th>{{ t('answers') }}</th><th>{{ t('pValue') }}</th><th>{{ t('empiricalB') }}</th></tr></thead>
            <tbody>
              <tr v-for="r in bankData.templates" :key="r.tid">
                <td class="mono small">{{ r.tid }}</td>
                <td class="small">{{ r.chapter }}</td>
                <td class="small">{{ typeName(r.type) }}</td>
                <td class="mono small">{{ r.b }}</td>
                <td class="mono small">{{ r.a }}</td>
                <td class="mono small">{{ r.attempts }}</td>
                <td class="mono small">{{ r.p_value === null ? '—' : r.p_value }}</td>
                <td class="mono small">{{ r.empirical_b === null ? '—' : r.empirical_b }}</td>
              </tr>
            </tbody>
          </table>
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
    });                                                                             // 应用配置结束

    app.mount("#app");                                                              // 挂载
})();                                                                             // IIFE 结束
