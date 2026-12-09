// app.js —— “心理健康陪伴机器人”前端单页应用（Vue 3 全局构建，零打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，一键切中文）；
// 2. Vue 应用：登录 / 陪伴对话 / 情绪打卡 / 练习 / 资源 / 历史 / 设置 / 管理端；
// 3. 所有请求都走 UI.request（自动附带 Bearer 令牌、统一错误处理、401 回登录页）。
//
// 为什么用 in-DOM 模板：项目要求“双击 EXE 就能用”，不能引入 Node 构建链，
// 因此模板写成字符串，交给 vue.global.prod.js 自带的运行时编译器解析。

(function () {                                                                   // IIFE：避免污染全局
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 常用组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navChat: "Companion chat",
            navMood: "Mood journal",
            navExercises: "Exercises",
            navResources: "Resources",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navRisk: "Risk events",
            chatTitle: "Companion chat",
            chatSub: "A structured listening conversation. It reflects, empathises and only then suggests — never diagnoses.",
            stageNow: "Stage",
            stageProgress: "Conversation stage",
            turn: "Turn",
            resetChat: "Start a new conversation",
            placeholder: "Type what is on your mind… (Enter to send, Shift+Enter for a new line)",
            send: "Send",
            thinking: "Listening…",
            you: "You",
            companion: "Companion",
            sentiment: "Sentiment",
            intent: "Intent",
            risk: "Risk",
            confidence: "confidence",
            quick1: "I feel anxious lately",
            quick2: "I cannot sleep at night",
            quick3: "I feel worthless",
            quick4: "I am exhausted from work",
            quick5: "Thank you for listening",
            crisisTitle: "Please reach a real person now",
            crisisBody: "Your message shows a serious risk signal. This companion cannot keep you safe on its own — a hotline or a clinician can.",
            hotlines: "Crisis hotlines",
            callNow: "Call",
            tips: "Small next steps",
            disclaimer: "Boundary",
            boundary1: "Not a diagnosis, not therapy",
            boundary2: "No data leaves this machine",
            boundary3: "Crisis signals always show hotlines",
            sideTitle: "How this conversation works",
            sideHint: "The order matters: listening before advice is what makes advice usable.",
            moodTitle: "Mood journal",
            moodSub: "One check-in a day is enough. The EMA line smooths single bad days so you can see the direction.",
            howFeel: "How do you feel right now?",
            tags: "What is it about?",
            note: "Anything you want to remember",
            saveCheckIn: "Save check-in",
            trend: "EMA trend",
            ema: "EMA",
            average: "Average",
            checkins: "Check-ins",
            best: "Best",
            worst: "Worst",
            direction: "Direction",
            distribution: "Score distribution",
            noMood: "No check-ins yet",
            noMoodHint: "Pick a score above and save — the chart appears immediately.",
            score1: "Awful",
            score2: "Low",
            score3: "Okay",
            score4: "Good",
            score5: "Great",
            saved: "Saved",
            emaFormula: "EMA smoothing 0.35",
            exTitle: "Exercises",
            exSub: "Three evidence-based tools: a CBT worksheet, paced breathing, and sensory grounding.",
            cbt: "CBT three-column worksheet",
            situation: "Situation",
            thought: "Automatic thought",
            balanced: "Balanced response",
            distortion: "Which thinking trap is it?",
            saveRow: "Save worksheet",
            questions: "Questions that loosen the thought",
            breathing: "4-7-8 breathing",
            start: "Start",
            pause: "Pause",
            reset: "Reset",
            cycle: "Round",
            phaseInhale: "Inhale",
            phaseHold: "Hold",
            phaseExhale: "Exhale",
            breathingDone: "Practice logged. Notice how your body feels now.",
            grounding: "5-4-3-2-1 grounding",
            practices: "Everyday practices",
            minutes: "min",
            resTitle: "Resources",
            resSub: "Hotlines, psychoeducation and mindfulness scripts. Everything is built in and works offline.",
            hotlineTitle: "If you need a human voice",
            articles: "Read when you have five minutes",
            mindfulness: "Mindfulness scripts",
            selfHelp: "Five things that help today",
            readMore: "Read",
            collapse: "Collapse",
            historyTitle: "History",
            historySub: "Conversation turns, check-ins and risk events stored under this account.",
            chats: "Conversation turns",
            moods: "Mood check-ins",
            risks: "Risk events",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and local data.",
            account: "Account",
            username: "Username",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Member",
            createdAt: "Created",
            changePassword: "Change password",
            oldPassword: "Current password",
            newPassword: "New password (min 6)",
            updatePassword: "Update password",
            passwordUpdated: "Password updated. Other sessions were signed out.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            methodTitle: "AI methods used",
            about: "About this build",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            active: "Active",
            inactive: "Disabled",
            resetPwd: "Reset password",
            deleteUser: "Delete",
            confirmDelete: "Delete this account and all its records?",
            userCreated: "User created",
            deleted: "Deleted",
            adminAudit: "Audit log",
            adminAuditSub: "Authentication and administrative events, newest first.",
            exportCsv: "Export CSV",
            time: "Time",
            user: "User",
            action: "Action",
            detail: "Detail",
            noAudit: "No events.",
            adminStats: "Analytics",
            adminStatsSub: "Accounts, records and recent activity.",
            totalUsers: "Users",
            admins: "Admins",
            activeUsers: "Active",
            todayNew: "New today",
            totalRecords: "Records",
            auditEvents: "Audit events",
            todayEvents: "Events today",
            uptime: "Uptime",
            actionsDist: "Action distribution",
            riskTitle: "Risk events",
            riskSub: "Every high-risk conversation is logged with its score and trigger. This is a safety trace, not a diagnosis.",
            riskLevel: "Level",
            riskScore: "Score",
            riskPreview: "What triggered it",
            riskReasons: "Reasons",
            byLevel: "By level",
            byDay: "Last days",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "A companion that listens before it advises.",
            authSub: "Sentiment analysis reads each sentence, a naive Bayes model reads the intent, and a state machine keeps the conversation moving from listening to resources.",
            authPoint1: "Empathetic multi-turn dialogue with six stages",
            authPoint2: "Per-sentence sentiment and risk scoring",
            authPoint3: "Mood trend, CBT worksheet and breathing timer",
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
            guestNote: "Sign in to save your journal",
            welcomeUser: "Signed in as",
            clear: "Cancel",
            confirm: "Confirm",
            ok: "OK",
            close: "Close",
            refresh: "Refresh",
            critical: "critical",
            high: "high",
            moderate: "moderate",
            low: "low",
            emptyChat: "Say anything — a sentence is enough to start.",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navChat: "陪伴对话",
            navMood: "情绪打卡",
            navExercises: "练习",
            navResources: "资源",
            navHistory: "历史",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navRisk: "风险事件",
            chatTitle: "陪伴对话",
            chatSub: "有结构的倾听式对话：先复述、再共情，最后才给建议——不做任何诊断。",
            stageNow: "阶段",
            stageProgress: "对话阶段",
            turn: "轮次",
            resetChat: "开始新的对话",
            placeholder: "说说你在想什么……（Enter 发送，Shift+Enter 换行）",
            send: "发送",
            thinking: "正在听……",
            you: "你",
            companion: "陪伴者",
            sentiment: "情感",
            intent: "意图",
            risk: "风险",
            confidence: "置信度",
            quick1: "我最近很焦虑",
            quick2: "我晚上睡不着",
            quick3: "我觉得自己很没用",
            quick4: "工作让我很疲惫",
            quick5: "谢谢你的倾听",
            crisisTitle: "请立刻联系一个真实的人",
            crisisBody: "你的话里出现了明显的风险信号。这个机器人无法独自保障你的安全，热线或医生可以。",
            hotlines: "危机热线",
            callNow: "拨打",
            tips: "可以马上做的小事",
            disclaimer: "边界",
            boundary1: "不是诊断，也不是治疗",
            boundary2: "数据不离开本机",
            boundary3: "危机信号一定展示热线",
            sideTitle: "这段对话怎么运作",
            sideHint: "顺序很关键：先倾听，建议才会被接受。",
            moodTitle: "情绪打卡",
            moodSub: "每天一次就够。EMA 折线会平滑掉单日波动，让你看到走向。",
            howFeel: "此刻你的状态如何？",
            tags: "和什么有关？",
            note: "想留下的一句话",
            saveCheckIn: "保存打卡",
            trend: "EMA 趋势",
            ema: "EMA",
            average: "平均分",
            checkins: "打卡次数",
            best: "最好",
            worst: "最差",
            direction: "走向",
            distribution: "分数分布",
            noMood: "还没有打卡",
            noMoodHint: "先选一个分数并保存，图表会立刻出现。",
            score1: "很糟",
            score2: "低落",
            score3: "一般",
            score4: "不错",
            score5: "很好",
            saved: "已保存",
            emaFormula: "EMA 平滑系数 0.35",
            exTitle: "练习",
            exSub: "三个有证据支持的工具：CBT 三栏表、节律呼吸、感官接地。",
            cbt: "CBT 三栏表",
            situation: "情境",
            thought: "自动念头",
            balanced: "平衡回应",
            distortion: "它属于哪种思维陷阱？",
            saveRow: "保存这一行",
            questions: "让念头松动的提问",
            breathing: "4-7-8 呼吸",
            start: "开始",
            pause: "暂停",
            reset: "重置",
            cycle: "第几轮",
            phaseInhale: "吸气",
            phaseHold: "屏息",
            phaseExhale: "呼气",
            breathingDone: "练习已记录。留意一下此刻身体的感觉。",
            grounding: "5-4-3-2-1 接地",
            practices: "日常小练习",
            minutes: "分钟",
            resTitle: "资源",
            resSub: "热线、心理教育与正念脚本，全部内置，离线可用。",
            hotlineTitle: "如果需要一个真实的声音",
            articles: "五分钟能读完的文章",
            mindfulness: "正念脚本",
            selfHelp: "今天就能用上的五件事",
            readMore: "展开",
            collapse: "收起",
            historyTitle: "历史记录",
            historySub: "当前账号下的对话轮次、打卡与风险事件。",
            chats: "对话轮次",
            moods: "情绪打卡",
            risks: "风险事件",
            noHistory: "暂无记录。",
            delete: "删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            username: "用户名",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "成员",
            createdAt: "创建于",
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
            active: "启用",
            inactive: "已停用",
            resetPwd: "重置密码",
            deleteUser: "删除",
            confirmDelete: "确定删除该账号及其全部记录？",
            userCreated: "用户已创建",
            deleted: "已删除",
            adminAudit: "审计日志",
            adminAuditSub: "登录与管理事件，最新在前。",
            exportCsv: "导出 CSV",
            time: "时间",
            user: "用户",
            action: "动作",
            detail: "详情",
            noAudit: "暂无事件。",
            adminStats: "数据统计",
            adminStatsSub: "账号、业务记录与近期活跃度。",
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",
            riskTitle: "风险事件",
            riskSub: "每次高风险对话都会记录分数与触发原因。这是安全留痕，不是诊断。",
            riskLevel: "等级",
            riskScore: "分数",
            riskPreview: "触发内容",
            riskReasons: "原因",
            byLevel: "按等级",
            byDay: "近期分布",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "一个先倾听、再建议的陪伴者。",
            authSub: "情感分析读懂每一句，朴素贝叶斯识别意图，状态机把对话从倾听一路推进到资源。",
            authPoint1: "六阶段的多轮共情对话",
            authPoint2: "逐句情感与风险评分",
            authPoint3: "情绪趋势、CBT 三栏表与呼吸计时",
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
            guestNote: "登录后可保存你的记录",
            welcomeUser: "当前登录",
            clear: "取消",
            confirm: "确认",
            ok: "好",
            close: "关闭",
            refresh: "刷新",
            critical: "危急",
            high: "高",
            moderate: "中",
            low: "低",
            emptyChat: "随便说一句就好，一句话就能开始。",
        },
    };                                                                             // 字典结束

    // 情绪分数量表（与后端 /api/engine/mood 的 scale 保持一致）
    const SCALE = [                                                                // 1~5 分
        {score: 1, en: "Awful", zh: "很糟", tone: "var(--danger)"},                  // 最差
        {score: 2, en: "Low", zh: "低落", tone: "#f08a5d"},                          // 低落
        {score: 3, en: "Okay", zh: "一般", tone: "var(--warn)"},                     // 一般
        {score: 4, en: "Good", zh: "不错", tone: "#59c3a3"},                          // 不错
        {score: 5, en: "Great", zh: "很好", tone: "var(--ok)"},                       // 最好
    ];                                                                             // 结束

    // 页面 -> 顶栏标题键
    const PAGE_TITLE = {
        chat: "chatTitle", mood: "moodTitle", exercises: "exTitle", resources: "resTitle",
        history: "historyTitle", settings: "settingsTitle", users: "adminUsers",
        audit: "adminAudit", stats: "adminStats", risk: "riskTitle"
    };

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Mind Companion",
                name_zh: "心理健康陪伴机器人",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17838,
                version: "1.0.0",
                accent: "#8b5cf6",
                accent2: "#22d3a6"
            });
            const lang = ref(UI.getLang("en"));                                         // 语言，默认英文
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("chat");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 对话状态
            const sessionId = ref(loadSessionId());                                     // 会话 id（游客区分）
            const messages = ref([]);                                                   // 消息列表
            const chatInput = ref("");                                                  // 输入框
            const chatBusy = ref(false);                                                // 等待回复
            const lastData = ref(null);                                                 // 最近一次回复的完整数据
            const chatBox = ref(null);                                                  // 滚动容器
            const stages = ref([]);                                                     // 阶段元信息（前端内置）

            // ---------------- 情绪打卡状态
            const mood = reactive({points: [], labels: [], stats: {}, ema: null});     // 打卡数据
            const moodForm = reactive({score: 3, tags: [], note: ""});                 // 打卡表单
            const tagOptions = ref([]);                                                 // 标签选项
            const moodBusy = ref(false);                                                // 保存中

            // ---------------- 练习状态
            const exercises = ref({cbt: null, breathing: null, grounding: null, practices: []});  // 练习库
            const cbt = reactive({situation: "", thought: "", balanced: "", distortion: ""});     // 三栏表
            const cbtRows = ref([]);                                                    // 本次会话保存的行
            const breathe = reactive({running: false, phase: 0, left: 4, cycle: 1, total: 0});     // 呼吸计时器
            let breatheTimer = null;                                                    // 计时器句柄

            // ---------------- 资源 / 历史 / 管理状态
            const resources = ref({hotlines: [], articles: [], mindfulness: [], self_help: []});  // 资源
            const openArticle = ref("");                                                // 展开的文章 id
            const historyData = reactive({chats: [], moods: [], risks: []});           // 历史
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘
            const risk = reactive({events: [], levels: {}, series: [], total: 0});      // 风险事件
            const pwdForm = reactive({old_password: "", new_password: ""});             // 改密
            const feedback = reactive({rating: 5, comment: ""});                        // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                     // 按语言
            };
            const pageTitle = computed(function () {
                return t(PAGE_TITLE[page.value] || "chatTitle");
            });  // 顶栏标题
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{                                                         // 第一组
                    label: t("navChat"),                                                    // 组名
                    items: [                                                                // 项目
                        {id: "chat", icon: "✿", key: "navChat"},                             // 对话
                        {id: "mood", icon: "◍", key: "navMood"},                             // 打卡
                        {id: "exercises", icon: "◎", key: "navExercises"},                    // 练习
                        {id: "resources", icon: "❖", key: "navResources"},                    // 资源
                        {id: "history", icon: "◷", key: "navHistory"},                        // 历史
                    ],
                }];
                if (isAdmin.value) {                                                      // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [                             // 管理组
                            {id: "users", icon: "☷", key: "navUsers"},                            // 用户
                            {id: "risk", icon: "⚠", key: "navRisk"},                              // 风险
                            {id: "audit", icon: "☰", key: "navAudit"},                            // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                            // 统计
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const quickPrompts = computed(function () {                                  // 快捷提问
                return [t("quick1"), t("quick2"), t("quick3"), t("quick4"), t("quick5")];  // 五条
            });
            const stageList = computed(function () {                                     // 六阶段展示
                return [                                                                  // 阶段列表
                    {id: "listen", en: "Listen", zh: "倾听"},                              // 一
                    {id: "reflect", en: "Reflect", zh: "复述"},                            // 二
                    {id: "empathize", en: "Empathize", zh: "共情"},                        // 三
                    {id: "explore", en: "Explore", zh: "探索"},                            // 四
                    {id: "suggest", en: "Suggest", zh: "建议"},                            // 五
                    {id: "resource", en: "Resources", zh: "资源"},                          // 六
                ];                                                                        // 结束
            });
            const currentStageIndex = computed(function () {                             // 当前阶段下标
                const stage = lastData.value && lastData.value.stage ? lastData.value.stage.id : "listen";  // 取阶段
                return stageList.value.findIndex(function (s) {
                    return s.id === stage;
                });  // 查找下标
            });
            const riskLevel = computed(function () {                                     // 当前风险等级
                return lastData.value && lastData.value.risk ? lastData.value.risk.level : "low";  // 默认低
            });
            const showCrisis = computed(function () {                                    // 是否展示危机横幅
                return riskLevel.value === "critical" || riskLevel.value === "high";        // 高危
            });
            const moodChart = computed(function () {                                     // EMA 折线图
                const values = mood.points.map(function (p) {
                    return p.ema;
                });             // EMA 序列
                if (!values.length) {
                    return "";
                }                                          // 空数据
                return UI.lineChart(values, {width: 640, height: 210, labels: mood.labels, decimals: 2});  // 画图
            });
            const moodBars = computed(function () {                                      // 分数分布柱状图
                const dist = (mood.stats && mood.stats.distribution) || [0, 0, 0, 0, 0];     // 分布
                const items = dist.map(function (count, index) {                            // 转成图表项
                    return {label: String(index + 1), value: count, color: SCALE[index].tone};  // 标签与颜色
                });
                return UI.barChart(items, {width: 640, height: 190});                     // 画图
            });
            const riskBars = computed(function () {                                      // 风险等级柱状图
                const levels = risk.levels || {};                                          // 等级计数
                const items = ["critical", "high", "moderate", "low"].map(function (lv) {   // 四个等级
                    return {
                        label: lv, value: levels[lv] || 0,                               // 标签与数值
                        color: lv === "critical" ? "var(--danger)" : (lv === "high" ? "#f08a5d" : (lv === "moderate" ? "var(--warn)" : "var(--ok)"))
                    };
                });
                return UI.barChart(items, {width: 640, height: 200});                     // 画图
            });
            const riskLine = computed(function () {                                      // 风险按天折线
                const series = risk.series || [];                                          // 序列
                if (!series.length) {
                    return "";
                }                                          // 空
                return UI.lineChart(series.map(function (s) {
                        return s.count;
                    }),           // 数值
                    {
                        width: 640, height: 190, labels: series.map(function (s) {
                            return s.day.slice(5);
                        }), decimals: 0
                    });  // 配置
            });
            const breathePhase = computed(function () {                                  // 当前呼吸阶段
                const phases = (exercises.value.breathing && exercises.value.breathing.phases) || [];  // 阶段数组
                if (!phases.length) {
                    return {en: "Inhale", zh: "吸气", seconds: 4};
                }    // 兜底
                return phases[breathe.phase % phases.length];                              // 取当前
            });
            const breathePercent = computed(function () {                                // 圆环进度 0~1
                const total = breathePhase.value.seconds || 1;                             // 当前阶段总秒数
                return Math.max(0, Math.min(1, 1 - (breathe.left - 1) / total));            // 倒计时比例
            });
            const breatheRounds = computed(function () {                                 // 建议轮数
                return (exercises.value.breathing && exercises.value.breathing.rounds) || 4; // 默认 4
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html lang
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                    // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页面
                if (target === "mood") {
                    loadMood();
                }                                     // 打卡数据
                if (target === "exercises") {
                    loadExercises();
                }                            // 练习库
                if (target === "resources") {
                    loadResources();
                }                            // 资源
                if (target === "history") {
                    loadHistory();
                }                                // 历史
                if (target === "users") {
                    loadUsers();
                }                                    // 用户
                if (target === "audit") {
                    loadAudit();
                }                                    // 审计
                if (target === "stats") {
                    loadStats();
                }                                    // 统计
                if (target === "risk") {
                    loadRisk();
                }                                      // 风险
                window.scrollTo({top: 0, behavior: "smooth"});                            // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                         // 首字母头像
            function lines(text) {
                return String(text || "").split("\n").filter(function (l) {
                    return l !== "";
                });
            }  // 按行拆段
            function loadSessionId() {                                                   // 读取/生成会话 id
                try {
                    let value = localStorage.getItem("mind.session");                        // 读本地
                    if (!value) {
                        value = "s" + Math.random().toString(36).slice(2, 10);
                        localStorage.setItem("mind.session", value);
                    }  // 生成
                    return value;                                                            // 返回
                } catch (e) {
                    return "s-anon";
                }                                            // 存储不可用
            }

            function scrollChat() {                                                      // 聊天滚到底
                nextTick(function () {                                                     // 等 DOM 更新
                    if (chatBox.value) {
                        chatBox.value.scrollTop = chatBox.value.scrollHeight;
                    }  // 设滚动位置
                });
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim()) {
                    UI.toast("Username required", "warn");
                    return;
                }  // 前端校验
                if (authForm.password.length < 6) {
                    UI.toast("Password must be at least 6 characters", "warn");
                    return;
                }  // 校验
                authBusy.value = true;                                                     // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}          // 两字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                // 存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    authBusy.value = false;
                }                                        // 收尾
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "chat";                                                      // 回到对话
                if (!messages.value.length) {
                    seedGreeting();
                }                            // 欢迎语
                await Promise.all([loadMood(), loadResources()]);                          // 并行预热
            }

            function seedGreeting() {                                                   // 生成欢迎语
                messages.value = [{
                    role: "assistant",                                            // 助手消息
                    en: "Hi. I'm here to listen first. There is no right way to start — one sentence is enough. If you are in immediate danger, please tell me and I will show you hotlines right away.",  // 英文
                    zh: "你好。我会先听。没有“正确的开场方式”，一句话就够。如果你正处于危险之中，请告诉我，我会立刻给出热线。",  // 中文
                    chip: null
                }];                                                          // 无标签
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }     // 尽力通知后端
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                messages.value = [];                                                      // 清消息
                lastData.value = null;                                                    // 清状态
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast("Session expired, please sign in again", "warn");                 // 提示
            }

            // ---------------- 对话
            async function send(text) {                                                 // 发送消息
                const message = (text !== undefined ? text : chatInput.value).trim();       // 取文本
                if (!message || chatBusy.value) {
                    return;
                }                                // 空或忙碌
                messages.value.push({role: "user", en: message, zh: message, chip: null});  // 加入用户消息
                chatInput.value = "";                                                     // 清输入
                chatBusy.value = true;                                                    // 忙碌
                scrollChat();                                                             // 滚动
                try {
                    const data = await UI.post("/api/engine/chat", {                        // 请求
                        message: message, session_id: sessionId.value, lang: lang.value,        // 参数
                    });
                    lastData.value = data;                                                   // 保存完整数据
                    messages.value.push({
                        role: "assistant",                                 // 助手消息
                        en: data.reply_en, zh: data.reply_zh,                                  // 双语正文
                        chip: {stage: data.stage, sentiment: data.sentiment, intent: data.intent, risk: data.risk},
                        tips: data.tips, hotlines: data.hotlines
                    });                             // 附加信息
                    scrollChat();                                                            // 滚动
                    if (data.risk.level === "critical" || data.risk.level === "high") {        // 高危提醒
                        UI.toast(t("crisisTitle"), "error");                                    // 强提示
                    }
                } catch (e) {
                    messages.value.push({
                        role: "assistant",
                        en: "Error: " + e.message,
                        zh: "出错了：" + e.message,
                        chip: null
                    });  // 报错气泡
                } finally {
                    chatBusy.value = false;
                }                                       // 收尾
            }

            async function resetChat() {                                                // 开始新对话
                try {
                    await UI.post("/api/engine/session/reset", {session_id: sessionId.value});
                } catch (e) { /* 忽略 */
                }
                seedGreeting();                                                            // 重置气泡
                lastData.value = null;                                                     // 清状态
                UI.toast(t("resetChat"), "ok");                                            // 提示
            }

            function riskChipClass(level) {                                             // 风险徽章样式
                if (level === "critical") {
                    return "danger";
                }                             // 危急
                if (level === "high") {
                    return "danger";
                }                                 // 高
                if (level === "moderate") {
                    return "warn";
                }                                // 中
                return "ok";                                                               // 低
            }

            function sentimentText(value) {                                             // 情感分展示
                return (Number(value) >= 0 ? "+" : "") + Number(value).toFixed(2);          // 带符号两位小数
            }

            // ---------------- 情绪打卡
            async function loadMood() {                                                 // 读取打卡序列
                try {
                    const data = await UI.get("/api/engine/mood?days=60");                   // 请求
                    mood.points = data.points || [];                                          // 点
                    mood.labels = data.labels || [];                                          // x 轴
                    mood.stats = data.stats || {};                                            // 统计
                    mood.ema = data.ema;                                                      // 最新 EMA
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function loadTagOptions() {                                           // 读取预置标签
                try {
                    const data = await UI.get("/api/engine/mood/tags");                       // 请求
                    tagOptions.value = data.tags || [];                                       // 保存
                } catch (e) { /* 静默：标签不是关键路径 */
                }
            }

            function toggleTag(id) {                                                    // 选中 / 取消标签
                const index = moodForm.tags.indexOf(id);                                   // 查找
                if (index >= 0) {
                    moodForm.tags.splice(index, 1);
                }                         // 取消
                else {
                    moodForm.tags.push(id);
                }                                           // 选中
            }

            async function saveMood() {                                                 // 保存打卡
                moodBusy.value = true;                                                    // 忙碌
                try {
                    const data = await UI.post("/api/engine/mood", {
                        score: moodForm.score,
                        tags: moodForm.tags,
                        note: moodForm.note
                    });  // 请求
                    mood.points = data.points || [];                                          // 刷新点
                    mood.stats = data.stats || {};                                            // 统计
                    mood.ema = data.ema;                                                      // EMA
                    mood.labels = mood.points.map(function (p) {
                        return String(p.at).slice(5, 10);
                    });  // 重建标签
                    moodForm.note = "";                                                       // 清备注
                    UI.toast(t("saved"), "ok");                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
                finally {
                    moodBusy.value = false;
                }                                         // 收尾
            }

            function scoreLabel(score) {                                                // 分数文案
                const item = SCALE.find(function (s) {
                    return s.score === score;
                });        // 查找
                return item ? localText(item.en, item.zh) : String(score);                  // 返回
            }

            // ---------------- 练习
            async function loadExercises() {                                            // 读取练习库
                try {
                    const data = await UI.get("/api/engine/exercises");                       // 请求
                    exercises.value = data;                                                   // 保存
                    if (!breathe.total) {
                        breathe.left = (data.breathing.phases[0] || {}).seconds || 4;
                    }  // 初始化倒计时
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function startBreathing() {                                                  // 开始计时
                if (breathe.running) {
                    return;
                }                                            // 已在跑
                breathe.running = true;                                                     // 标记
                if (breathe.left <= 0) {
                    breathe.left = breathePhase.value.seconds;
                }       // 保证有值
                breatheTimer = setInterval(tickBreathing, 1000);                            // 每秒一 tick
            }

            function pauseBreathing() {                                                  // 暂停
                breathe.running = false;                                                   // 标记
                if (breatheTimer) {
                    clearInterval(breatheTimer);
                    breatheTimer = null;
                }     // 清计时器
            }

            function resetBreathing() {                                                  // 重置
                pauseBreathing();                                                          // 先停
                breathe.phase = 0;                                                         // 回到吸气
                breathe.cycle = 1;                                                         // 第一轮
                breathe.total = 0;                                                         // 累计秒数清零
                breathe.left = breathePhase.value.seconds;                                  // 倒计时复位
            }

            function tickBreathing() {                                                   // 每秒推进
                breathe.total += 1;                                                        // 累计
                breathe.left -= 1;                                                         // 倒计时
                if (breathe.left > 0) {
                    return;
                }                                           // 还没到点
                const phases = exercises.value.breathing.phases;                            // 阶段数组
                breathe.phase += 1;                                                        // 下一阶段
                if (breathe.phase >= phases.length) {                                       // 一轮结束
                    breathe.phase = 0;                                                       // 回到吸气
                    breathe.cycle += 1;                                                      // 轮数加一
                }
                if (breathe.cycle > breatheRounds.value) {                                  // 完成建议轮数
                    pauseBreathing();                                                        // 停止
                    breathe.cycle = breatheRounds.value;                                     // 保持显示
                    logExercise("breathing", breathe.total);                                 // 记录练习
                    UI.toast(t("breathingDone"), "ok");                                      // 提示
                    return;                                                                  // 结束
                }
                breathe.left = phases[breathe.phase].seconds;                               // 新阶段倒计时
            }

            async function logExercise(type, duration, entry) {                          // 记录一次练习
                try {
                    await UI.post("/api/engine/exercise/log", {type: type, duration: duration, entry: entry || {}});  // 请求
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function saveCbt() {                                                         // 保存三栏表
                if (!cbt.situation.trim() || !cbt.thought.trim()) {
                    UI.toast("Situation and thought are required", "warn");
                    return;
                }  // 校验
                cbtRows.value.unshift({
                    situation: cbt.situation,
                    thought: cbt.thought,
                    balanced: cbt.balanced,
                    distortion: cbt.distortion,
                    at: new Date().toISOString().slice(0, 16).replace("T", " ")
                });  // 本地列表
                logExercise("cbt", 10, {
                    situation: cbt.situation,
                    thought: cbt.thought,
                    balanced: cbt.balanced,
                    distortion: cbt.distortion
                });  // 落库
                cbt.situation = "";
                cbt.thought = "";
                cbt.balanced = "";
                cbt.distortion = "";  // 清空
                UI.toast(t("saved"), "ok");                                                 // 提示
            }

            function distortionLabel(id) {                                              // 扭曲类型名
                const list = (exercises.value.cbt && exercises.value.cbt.distortions) || [];  // 列表
                const found = list.find(function (d) {
                    return d.id === id;
                });               // 查找
                return found ? localText(found.en, found.zh) : id;                          // 返回
            }

            // ---------------- 资源
            async function loadResources() {                                            // 读取资源库
                try {
                    const data = await UI.get("/api/engine/resources");                       // 请求
                    resources.value = data;                                                   // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            function toggleArticle(id) {                                                // 展开 / 收起文章
                openArticle.value = openArticle.value === id ? "" : id;                     // 切换
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 读取三类历史
                try {
                    const chat = await UI.get("/api/records?kind=chat");                     // 对话轮次
                    const moods = await UI.get("/api/records?kind=mood");                    // 打卡
                    const risks = await UI.get("/api/records?kind=risk_event");              // 风险
                    historyData.chats = chat;                                                // 保存
                    historyData.moods = moods;                                               // 保存
                    historyData.risks = risks;                                               // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function deleteRecord(kind, item) {                                    // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                  // 删除
                    historyData[kind] = historyData[kind].filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                           // 修改密码
                if (pwdForm.new_password.length < 6) {
                    UI.toast("New password must be at least 6 characters", "warn");
                    return;
                }  // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                  // 新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                      // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function submitFeedback() {                                           // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                    // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                            // 请求
                    users.value = data.users;                                                 // 用户
                    userStats.value = data.stats;                                             // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function createUser() {                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("createUser"),                                                   // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                     // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                    // 确认
                            onClick: function (box) {                                             // 读表单
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;      // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            }
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                // 取消
                try {
                    await UI.post("/api/admin/users", payload);                               // 请求
                    UI.toast(t("userCreated"), "ok");                                          // 提示
                    await loadUsers();                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function toggleActive(u) {                                            // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});         // 请求
                    await loadUsers();                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function resetUserPassword(u) {                                       // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");         // 输入
                if (!value) {
                    return;
                }                                                     // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function deleteUser(u) {                                              // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));           // 确认
                if (!ok) {
                    return;
                }                                                        // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                 // 请求
                    await loadUsers();                                                        // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function loadAudit() {                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }  // 请求
            }

            async function exportAudit() {                                              // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                           // 二进制
                    const url = URL.createObjectURL(blob);                                     // 临时地址
                    const a = document.createElement("a");                                    // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                         // 下载
                    URL.revokeObjectURL(url);                                                  // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function loadStats() {                                                // 仪表盘统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }  // 请求
            }

            function actionBars() {                                                     // 动作分布柱状图
                if (!stats.value) {
                    return "";
                }                                            // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            async function loadRisk() {                                                 // 风险事件
                try {
                    const query = isAdmin.value ? "?all=1" : "";                              // 管理员看全部
                    const data = await UI.get("/api/engine/risk" + query);                     // 请求
                    risk.events = data.events || [];                                           // 事件
                    risk.levels = data.levels || {};                                           // 等级计数
                    risk.series = data.series || [];                                           // 按天
                    risk.total = data.total || 0;                                              // 总数
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 初始化
            onMounted(async function () {                                               // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401
                UI.setTheme(theme.value);                                                  // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                  // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                      // 元信息
                    meta.value = m;                                                           // 保存
                    document.title = localText(m.name_en, m.name_zh);                          // 标题
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent", m.accent);
                    }  // 主色
                    if (m.accent2) {
                        document.documentElement.style.setProperty("--accent-2", m.accent2);
                    }  // 辅色
                    if (m.accent) {
                        document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                    }  // 淡底
                } catch (e) { /* 元信息失败不阻塞 */
                }
                await loadTagOptions();                                                    // 标签
                if (UI.getToken()) {                                                        // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                // 校验
                        await afterLogin(me.user);                                              // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                          // 失效清理
                }
                if (!messages.value.length) {
                    seedGreeting();
                }                              // 首屏欢迎
            });

            function hexToSoft(hex) {                                                   // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                             // 匹配
                if (!m) {
                    return "rgba(139,92,246,0.14)";
                }                                 // 默认
                const n = parseInt(m[1], 16);                                              // 数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 返回
            }

            // ---------------- 暴露给模板
            return {                                                                     // setup 返回值
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,  // 基础
                messages, chatInput, chatBusy, lastData, chatBox, stages, sessionId,        // 对话
                mood, moodForm, tagOptions, moodBusy, SCALE,                                // 打卡
                exercises, cbt, cbtRows, breathe, breathePhase, breathePercent, breatheRounds,  // 练习
                resources, openArticle, historyData,                                        // 资源 / 历史
                users, userStats, audit, stats, risk, pwdForm, feedback,                     // 管理
                navGroups, pageTitle, isAdmin, quickPrompts, stageList, currentStageIndex,   // 计算属性
                riskLevel, showCrisis, moodChart, moodBars, riskBars, riskLine,              // 图表
                toggleLang, toggleTheme, go, initials, lines, scrollChat,                    // 工具
                submitAuth, logout, send, resetChat, riskChipClass, sentimentText,           // 对话
                loadMood, loadTagOptions, toggleTag, saveMood, scoreLabel,                    // 打卡
                loadExercises, startBreathing, pauseBreathing, resetBreathing, saveCbt, distortionLabel,  // 练习
                loadResources, toggleArticle,                                                 // 资源
                loadHistory, deleteRecord,                                                    // 历史
                updatePassword, submitFeedback,                                               // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,            // 管理
                loadAudit, exportAudit, loadStats, actionBars, loadRisk,                      // 管理
            };                                                                           // 结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">MC</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 08</div>
      </div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b></div></div>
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
      <div class="brand-mark">MC</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 08 · Companion</div>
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
      <!-- ================= 陪伴对话 ================= -->
      <section v-if="page === 'chat'" class="fade-in">
        <div class="page-head"><h2>{{ t('chatTitle') }}</h2><p>{{ t('chatSub') }}</p></div>

        <div class="boundary">
          <b>{{ t('disclaimer') }}</b>
          <span class="sep">·</span>{{ t('boundary1') }}
          <span class="sep">·</span>{{ t('boundary2') }}
          <span class="sep">·</span>{{ t('boundary3') }}
        </div>

        <div class="grid side mt-16">
          <div class="card chat-card">
            <div class="card-head">
              <div class="card-title">{{ localText(meta.name_en, meta.name_zh) }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="resetChat">{{ t('resetChat') }}</button>
            </div>

            <div class="stage-track">
              <div class="stage-pill" v-for="(s, i) in stageList" :key="s.id"
                   :class="{ on: i === currentStageIndex, done: i < currentStageIndex }">
                <span class="num">{{ i + 1 }}</span>{{ lang === 'zh' ? s.zh : s.en }}
              </div>
            </div>

            <div class="crisis" v-if="showCrisis">
              <div class="crisis-head">⚠ {{ t('crisisTitle') }}</div>
              <div class="small">{{ t('crisisBody') }}</div>
              <div class="hotline-row">
                <a class="hotline" v-for="h in lastData.hotlines" :key="h.id" :href="'tel:' + h.phone">
                  <span class="phone">{{ h.phone }}</span>
                  <span class="name">{{ lang === 'zh' ? h.name_zh : h.name_en }}</span>
                </a>
              </div>
            </div>

            <div class="chat" ref="chatBox">
              <div class="msg" v-for="(m, i) in messages" :key="i" :class="m.role">
                <div class="avatar">{{ m.role === 'assistant' ? 'MC' : initials(user.display_name) }}</div>
                <div class="bubble">
                  <p v-for="(ln, j) in lines(lang === 'zh' ? m.zh : m.en)" :key="j">{{ ln }}</p>
                  <div class="msg-meta" v-if="m.chip">
                    <span class="chip accent">{{ lang === 'zh' ? m.chip.stage.zh : m.chip.stage.en }}</span>
                    <span class="chip">{{ t('sentiment') }} {{ sentimentText(m.chip.sentiment.score) }}</span>
                    <span class="chip">{{ lang === 'zh' ? m.chip.intent.zh : m.chip.intent.en }} {{ Math.round(m.chip.intent.confidence * 100) }}%</span>
                    <span class="chip" :class="riskChipClass(m.chip.risk.level)">{{ t('risk') }} {{ t(m.chip.risk.level) }}</span>
                  </div>
                  <ul class="tips" v-if="m.tips && m.tips.length">
                    <li v-for="(tip, k) in m.tips" :key="k">{{ lang === 'zh' ? tip.zh : tip.en }}</li>
                  </ul>
                </div>
              </div>
              <div class="msg assistant" v-if="chatBusy">
                <div class="avatar">MC</div>
                <div class="bubble"><span class="typing"><i></i><i></i><i></i></span> {{ t('thinking') }}</div>
              </div>
              <div class="empty" v-if="!messages.length">
                <div class="big">✿</div><div>{{ t('emptyChat') }}</div>
              </div>
            </div>

            <div class="composer">
              <textarea class="textarea" v-model="chatInput" @keydown.enter.exact.prevent="send()" :placeholder="t('placeholder')"></textarea>
              <button class="btn primary" @click="send()" :disabled="chatBusy || !chatInput.trim()">{{ t('send') }}</button>
            </div>
            <div class="quick mt-8">
              <button v-for="(q, i) in quickPrompts" :key="i" @click="send(q)">{{ q }}</button>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('sideTitle') }}</div>
              <div class="small muted">{{ t('sideHint') }}</div>
              <div class="divider"></div>
              <div class="signals" v-if="lastData">
                <div class="signal">
                  <span class="k">{{ t('sentiment') }}</span>
                  <span class="v mono" :class="lastData.sentiment.score < 0 ? 'danger-text' : 'ok-text'">{{ sentimentText(lastData.sentiment.score) }}</span>
                </div>
                <div class="signal">
                  <span class="k">{{ t('intent') }}</span>
                  <span class="v">{{ lang === 'zh' ? lastData.intent.zh : lastData.intent.en }}</span>
                </div>
                <div class="signal">
                  <span class="k">{{ t('confidence') }}</span>
                  <span class="v mono">{{ Math.round(lastData.intent.confidence * 100) }}%</span>
                </div>
                <div class="signal">
                  <span class="k">{{ t('risk') }}</span>
                  <span class="v"><span class="chip" :class="riskChipClass(lastData.risk.level)">{{ lastData.risk.level }} {{ lastData.risk.score }}</span></span>
                </div>
                <div class="signal">
                  <span class="k">{{ t('turn') }}</span>
                  <span class="v mono">{{ lastData.turn }}</span>
                </div>
              </div>
              <div class="faint small" v-else>{{ t('emptyChat') }}</div>
              <div class="divider" v-if="lastData && lastData.risk.reasons.length"></div>
              <div class="col" v-if="lastData && lastData.risk.reasons.length">
                <div class="tiny faint" v-for="(r, i) in lastData.risk.reasons" :key="i">• {{ lang === 'zh' ? r.zh : r.en }}</div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('tips') }}</div>
              <div class="col small muted">
                <div v-for="(tip, i) in (lastData && lastData.tips ? lastData.tips : [])" :key="i" class="tip-row">
                  <span class="dot"></span><span>{{ lang === 'zh' ? tip.zh : tip.en }}</span>
                </div>
                <div v-if="!lastData || !lastData.tips.length" class="faint">{{ t('sideHint') }}</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 情绪打卡 ================= -->
      <section v-if="page === 'mood'" class="fade-in">
        <div class="page-head"><h2>{{ t('moodTitle') }}</h2><p>{{ t('moodSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-title mb-8">{{ t('howFeel') }}</div>
            <div class="score-row">
              <button class="score-btn" v-for="s in SCALE" :key="s.score"
                      :class="{ on: moodForm.score === s.score }"
                      :style="{ '--tone': s.tone }" @click="moodForm.score = s.score">
                <span class="num">{{ s.score }}</span>
                <span class="lbl">{{ lang === 'zh' ? s.zh : s.en }}</span>
              </button>
            </div>
            <div class="field mt-16">
              <label class="label">{{ t('tags') }}</label>
              <div class="tag-list">
                <button class="tag" v-for="tag in tagOptions" :key="tag.id"
                        :class="{ on: moodForm.tags.indexOf(tag.id) >= 0 }" @click="toggleTag(tag.id)">
                  {{ lang === 'zh' ? tag.zh : tag.en }}
                </button>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('note') }}</label>
              <textarea class="textarea note" v-model="moodForm.note" maxlength="500"></textarea>
            </div>
            <button class="btn primary" @click="saveMood" :disabled="moodBusy">{{ moodBusy ? t('pleaseWait') : t('saveCheckIn') }}</button>

            <div class="divider"></div>
            <div class="grid cols-4">
              <div class="stat"><div class="k">{{ t('checkins') }}</div><div class="v">{{ (mood.stats && mood.stats.count) || 0 }}</div></div>
              <div class="stat"><div class="k">{{ t('average') }}</div><div class="v">{{ (mood.stats && mood.stats.average) || 0 }}</div></div>
              <div class="stat"><div class="k">{{ t('ema') }}</div><div class="v">{{ mood.ema === null ? '-' : mood.ema }}</div></div>
              <div class="stat"><div class="k">{{ t('direction') }}</div><div class="v" style="font-size:16px">{{ mood.stats ? localText(mood.stats.trend_en, mood.stats.trend_zh) : '-' }}</div></div>
            </div>
          </div>

          <div class="card">
            <div class="between mb-8">
              <div class="card-title">{{ t('trend') }}</div>
              <span class="chip">{{ t('emaFormula') }}</span>
            </div>
            <div v-if="moodChart" v-html="moodChart"></div>
            <div class="empty" v-else><div class="big">◍</div><div class="bold">{{ t('noMood') }}</div><div class="small">{{ t('noMoodHint') }}</div></div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('distribution') }}</div>
            <div v-html="moodBars"></div>
            <div class="legend">
              <span v-for="s in SCALE" :key="s.score"><i :style="{ background: s.tone }"></i>{{ s.score }} · {{ lang === 'zh' ? s.zh : s.en }}</span>
            </div>
          </div>
        </div>

        <div class="card mt-16" v-if="mood.stats && mood.stats.tags && mood.stats.tags.length">
          <div class="card-title mb-8">{{ t('tags') }}</div>
          <div class="tag-list">
            <span class="chip accent" v-for="tag in mood.stats.tags" :key="tag.tag">{{ tag.tag }} · {{ tag.count }}</span>
          </div>
        </div>
      </section>

      <!-- ================= 练习 ================= -->
      <section v-if="page === 'exercises'" class="fade-in">
        <div class="page-head"><h2>{{ t('exTitle') }}</h2><p>{{ t('exSub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('cbt') }}</div>
            <div class="small muted mb-16">{{ exercises.cbt ? localText(exercises.cbt.intro_en, exercises.cbt.intro_zh) : '' }}</div>
            <div class="cbt-grid">
              <div class="field">
                <label class="label">{{ t('situation') }}</label>
                <textarea class="textarea small-area" v-model="cbt.situation"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('thought') }}</label>
                <textarea class="textarea small-area" v-model="cbt.thought"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('balanced') }}</label>
                <textarea class="textarea small-area" v-model="cbt.balanced"></textarea>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('distortion') }}</label>
              <div class="tag-list">
                <button class="tag" v-for="d in (exercises.cbt ? exercises.cbt.distortions : [])" :key="d.id"
                        :class="{ on: cbt.distortion === d.id }" @click="cbt.distortion = d.id"
                        :title="lang === 'zh' ? d.hint_zh : d.hint_en">
                  {{ lang === 'zh' ? d.zh : d.en }}
                </button>
              </div>
            </div>
            <button class="btn primary" @click="saveCbt">{{ t('saveRow') }}</button>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('questions') }}</div>
            <div class="col small muted">
              <div v-for="(q, i) in (exercises.cbt ? (lang === 'zh' ? exercises.cbt.questions_zh : exercises.cbt.questions_en) : [])" :key="i">• {{ q }}</div>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('breathing') }}</div>
              <div class="small muted">{{ exercises.breathing ? localText(exercises.breathing.intro_en, exercises.breathing.intro_zh) : '' }}</div>
              <div class="breath-wrap">
                <div class="breath-ring" v-html="UI.donut(breathePercent, { size: 168, stroke: 12, color: 'var(--accent)' })"></div>
                <div class="breath-info">
                  <div class="breath-phase">{{ localText(breathePhase.en, breathePhase.zh) }}</div>
                  <div class="breath-count">{{ breathe.left }}</div>
                  <div class="small faint">{{ t('cycle') }} {{ breathe.cycle }} / {{ breatheRounds }}</div>
                </div>
              </div>
              <div class="row">
                <button class="btn primary" @click="startBreathing" :disabled="breathe.running">{{ t('start') }}</button>
                <button class="btn ghost" @click="pauseBreathing" :disabled="!breathe.running">{{ t('pause') }}</button>
                <button class="btn ghost" @click="resetBreathing">{{ t('reset') }}</button>
              </div>
              <div class="tiny faint mt-8">{{ exercises.breathing ? localText(exercises.breathing.note_en, exercises.breathing.note_zh) : '' }}</div>
            </div>

            <div class="card">
              <div class="card-title mb-8">{{ t('grounding') }}</div>
              <div class="small muted mb-8">{{ exercises.grounding ? localText(exercises.grounding.intro_en, exercises.grounding.intro_zh) : '' }}</div>
              <div class="ground-list">
                <div class="ground-item" v-for="step in (exercises.grounding ? exercises.grounding.steps : [])" :key="step.id">
                  <span class="count">{{ step.count }}</span>
                  <span>{{ lang === 'zh' ? step.zh : step.en }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('practices') }}</div>
          <div class="grid cols-4">
            <div class="practice" v-for="p in exercises.practices" :key="p.id">
              <div class="bold small">{{ lang === 'zh' ? p.zh : p.en }}</div>
              <div class="tiny faint">{{ p.minutes }} {{ t('minutes') }}</div>
            </div>
          </div>
          <div class="divider" v-if="cbtRows.length"></div>
          <div class="timeline" v-if="cbtRows.length">
            <div class="tl-item" v-for="(row, i) in cbtRows" :key="i">
              <div class="t">{{ row.at }} · {{ distortionLabel(row.distortion) }}</div>
              <div class="c">{{ row.situation }} → {{ row.thought }} → {{ row.balanced }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 资源 ================= -->
      <section v-if="page === 'resources'" class="fade-in">
        <div class="page-head"><h2>{{ t('resTitle') }}</h2><p>{{ t('resSub') }}</p></div>
        <div class="card mb-16">
          <div class="card-title mb-8">{{ t('hotlineTitle') }}</div>
          <div class="hotline-grid">
            <div class="hotline-card" v-for="h in resources.hotlines" :key="h.id">
              <div class="phone">{{ h.phone }}</div>
              <div class="bold small">{{ lang === 'zh' ? h.name_zh : h.name_en }}</div>
              <div class="tiny faint">{{ lang === 'zh' ? h.hours_zh : h.hours_en }}</div>
              <a class="btn sm mt-8" :href="'tel:' + h.phone">{{ t('callNow') }}</a>
            </div>
          </div>
        </div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('articles') }}</div>
            <div class="article" v-for="a in resources.articles" :key="a.id">
              <div class="between article-head" @click="toggleArticle(a.id)">
                <div class="bold small">{{ lang === 'zh' ? a.title_zh : a.title_en }}</div>
                <span class="tiny hl">{{ openArticle === a.id ? t('collapse') : t('readMore') }}</span>
              </div>
              <div class="small muted article-body" v-if="openArticle === a.id">{{ lang === 'zh' ? a.body_zh : a.body_en }}</div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('selfHelp') }}</div>
              <div class="col small muted">
                <div v-for="(s, i) in resources.self_help" :key="i" class="tip-row"><span class="dot"></span><span>{{ lang === 'zh' ? s.zh : s.en }}</span></div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('mindfulness') }}</div>
              <div class="mind" v-for="m in resources.mindfulness" :key="m.id">
                <div class="between">
                  <div class="bold small">{{ lang === 'zh' ? m.title_zh : m.title_en }}</div>
                  <span class="chip">{{ m.minutes }} {{ t('minutes') }}</span>
                </div>
                <ol class="tiny faint">
                  <li v-for="(line, i) in (lang === 'zh' ? m.script_zh : m.script_en)" :key="i">{{ line }}</li>
                </ol>
              </div>
            </div>
            <div class="card boundary-card">
              <div class="card-title mb-8">{{ t('disclaimer') }}</div>
              <div class="small muted">{{ lang === 'zh' ? resources.disclaimer_zh : resources.disclaimer_en }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('chats') }}</div>
            <div class="empty" v-if="!historyData.chats.length"><div class="big">✿</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="item in historyData.chats" :key="item.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(item.created_at) }} · {{ item.payload.stage }} · <span class="mono">{{ item.payload.sentiment }}</span></div>
                  <button class="btn sm ghost" @click="deleteRecord('chats', item)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ item.payload.message }}</div>
                <div class="tiny faint" v-if="item.payload.risk_level !== 'low'">{{ t('risk') }}: {{ item.payload.risk_level }} {{ item.payload.risk_score }}</div>
              </div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('moods') }}</div>
              <div class="empty" v-if="!historyData.moods.length"><div class="big">◍</div><div class="small">{{ t('noHistory') }}</div></div>
              <div class="timeline" v-else>
                <div class="tl-item" v-for="item in historyData.moods" :key="item.id">
                  <div class="between">
                    <div class="t">{{ UI.fmtDate(item.created_at) }} · {{ item.payload.score }} / 5 · {{ scoreLabel(item.payload.score) }}</div>
                    <button class="btn sm ghost" @click="deleteRecord('moods', item)">{{ t('delete') }}</button>
                  </div>
                  <div class="c">{{ (item.payload.tags || []).join(' · ') }} {{ item.payload.note }}</div>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('risks') }}</div>
              <div class="empty" v-if="!historyData.risks.length"><div class="big">✓</div><div class="small">{{ t('noHistory') }}</div></div>
              <div class="timeline" v-else>
                <div class="tl-item" v-for="item in historyData.risks" :key="item.id">
                  <div class="between">
                    <div class="t">{{ UI.fmtDate(item.created_at) }} · <span class="chip" :class="riskChipClass(item.payload.level)">{{ item.payload.level }}</span></div>
                    <button class="btn sm ghost" @click="deleteRecord('risks', item)">{{ t('delete') }}</button>
                  </div>
                  <div class="c">{{ item.payload.preview }}</div>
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
              <div class="seg">
                <button :class="{ on: lang === 'en' }" @click="lang !== 'en' && toggleLang()">English</button>
                <button :class="{ on: lang === 'zh' }" @click="lang !== 'zh' && toggleLang()">中文</button>
              </div>
            </div>
            <div class="between mb-16">
              <span class="small muted">{{ t('theme') }}</span>
              <div class="seg">
                <button :class="{ on: theme === 'dark' }" @click="theme !== 'dark' && toggleTheme()">{{ t('dark') }}</button>
                <button :class="{ on: theme === 'light' }" @click="theme !== 'light' && toggleTheme()">{{ t('light') }}</button>
              </div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n"
                      :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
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

      <!-- ================= 管理：风险事件 ================= -->
      <section v-if="page === 'risk' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('riskTitle') }}</h2><p>{{ t('riskSub') }}</p></div>
        <div class="grid cols-2 mb-16">
          <div class="card">
            <div class="card-title mb-8">{{ t('byLevel') }}</div>
            <div v-html="riskBars"></div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('byDay') }}</div>
            <div v-if="riskLine" v-html="riskLine"></div>
            <div class="empty" v-else><div class="small">{{ t('noHistory') }}</div></div>
          </div>
        </div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ risk.total }} {{ t('risks') }}</div>
            <button class="btn sm" @click="loadRisk">{{ t('refresh') || 'Refresh' }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('riskLevel') }}</th><th>{{ t('riskScore') }}</th><th>{{ t('riskPreview') }}</th><th>{{ t('riskReasons') }}</th></tr></thead>
            <tbody>
              <tr v-for="e in risk.events" :key="e.id">
                <td class="small faint nowrap">{{ e.at }}</td>
                <td><span class="chip" :class="riskChipClass(e.level)">{{ e.level }}</span></td>
                <td class="mono">{{ e.score }}</td>
                <td class="small muted" style="max-width:320px;word-break:break-word">{{ e.preview }}</td>
                <td class="small faint">{{ (e.reasons || []).map(function (r) { return r.id; }).join(', ') }}</td>
              </tr>
              <tr v-if="!risk.events.length"><td colspan="5" class="center faint" style="padding:28px">{{ t('noHistory') }}</td></tr>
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
    });                                                                          // 应用配置结束

    app.mount("#app");                                                            // 挂载
})();                                                                           // IIFE 结束
