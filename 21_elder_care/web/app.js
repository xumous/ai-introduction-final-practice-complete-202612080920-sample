// app.js —— 项目 21《智慧社区养老陪伴机器人》前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面：首页大卡 / 用药管理 / 聊天 / 一键呼救 / 健康打卡 / 家属视图 / 设置；
// 管理员额外有居民管理、用户管理、审计日志、数据统计。
//
// 老人友好的实现要点（与 style.css 配合）：
// 1. 全部字号放大、按钮最小高度 48px、对比度提高；
// 2. 首页最大信息是“现在几点 + 今天吃什么药 + 一键呼救”；
// 3. 重要动作都有二次确认（呼救、删除），并有语音播报（speechSynthesis，离线可用）；
// 4. 聊天回复自动朗读，可关闭；所有异步操作都有忙碌态与提示。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, onUnmounted, nextTick} = Vue;  // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 界面文案（英文默认）
        en: {                                                                        // 英文
            cancel: "Cancel",
            navHome: "Home",
            navMeds: "Medication",
            navChat: "Chat",
            navSOS: "Emergency",
            navCheckin: "Health check-in",
            navFamily: "Family view",
            navHistory: "History",
            navSettings: "Settings",
            historyTitle: "History",
            historySub: "Conversations, check-ins and emergency events in one timeline.",
            navAdmin: "Administration",
            navResidents: "Residents",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            authTitle: "A calm companion for everyday care.",
            authSub: "Big buttons, spoken replies, medication reminders, and a one-press emergency call. Everything runs on this machine.",
            authPoint1: "Dialect-aware conversation with a Naive Bayes intent model",
            authPoint2: "Medication reminders with pop-up and voice",
            authPoint3: "One-press SOS with contacts and location",
            homeTitle: "Good to see you",
            age: "Age",
            years: "years",
            room: "Room",
            conditions: "Conditions",
            quickMeds: "Take medicine",
            quickChat: "Talk to me",
            quickCheckin: "Health check-in",
            quickSOS: "Emergency call",
            quickMedsDesc: "See today's pills and times",
            quickChatDesc: "Speak or type, I will answer",
            quickCheckinDesc: "Blood pressure, sleep, mood",
            quickSOSDesc: "Call the first contact",
            todaySchedule: "Today's medication",
            nextReminder: "Next reminder",
            noMeds: "No reminders yet",
            noMedsHint: "Add your first medicine in Medication.",
            taken: "Taken",
            notTaken: "Not yet",
            markTaken: "Mark as taken",
            medsTitle: "Medication reminders",
            medsSub: "Add a medicine, choose times and frequency. The app will pop up and speak at the right moment.",
            addMed: "Add medicine",
            medName: "Medicine name",
            medDose: "Dose (e.g. 1 tablet)",
            medTimes: "Times (comma separated, e.g. 08:00,20:00)",
            frequency: "Frequency",
            note: "Note (optional)",
            save: "Save",
            saving: "Saving…",
            cancel: "Cancel",
            edit: "Edit",
            delete: "Delete",
            deleteConfirm: "Delete this reminder?",
            deleted: "Deleted",
            saved: "Saved",
            nextDue: "Next",
            noTimes: "No time set",
            medSaved: "Reminder saved",
            chatTitle: "Talk to me",
            chatSub: "You can type or speak. Dialect words are translated first, then a Naive Bayes model decides what you need.",
            chatPlaceholder: "Say something, for example: I feel a bit dizzy",
            send: "Send",
            voiceOn: "Voice on",
            voiceOff: "Voice off",
            understood: "Understood as",
            intent: "Intent",
            confidence: "Confidence",
            dialectHit: "Dialect words",
            normalized: "Normalized",
            sentiment: "Sentiment",
            rules: "Rules fired",
            emergencyBanner: "Emergency intent detected — the SOS button is on the home page.",
            quickQuestions: "Quick questions",
            clearChat: "Clear",
            chatGreeting: "Hello, I am here with you. What would you like to do today?",
            sosTitle: "Emergency call",
            sosSub: "Press the red button. Confirm, and the platform records the event and shows your contacts.",
            pressSOS: "SOS",
            sosHint: "One press calls the first family contact and the community worker (simulated).",
            sosConfirm: "Send the emergency call now?",
            sosSending: "Calling…",
            sosSent: "Emergency call recorded",
            sosResult: "Emergency card",
            contacts: "Emergency contacts",
            location: "Location",
            steps: "What to do now",
            sosHistory: "Recent emergency calls",
            noSOS: "No emergency calls recorded.",
            call: "Call",
            checkinTitle: "Health check-in",
            checkinSub: "Measure, then record. The trend chart shows whether things are getting better.",
            systolic: "Systolic (high)",
            diastolic: "Diastolic (low)",
            sleepHours: "Sleep (hours)",
            mood: "Mood today",
            moodGood: "Good",
            moodOk: "Okay",
            moodLow: "Low",
            noteLabel: "Anything else (optional)",
            submitCheckin: "Record today",
            recording: "Recording…",
            advice: "Advice",
            trendBP: "Blood pressure trend",
            trendSleep: "Sleep trend",
            recent: "Recent records",
            avgSys: "Avg systolic",
            avgDia: "Avg diastolic",
            avgSleep: "Avg sleep",
            count: "Records",
            noCheckin: "No records yet. Fill in the form and press Record today.",
            familyTitle: "Family view",
            familySub: "What the family contact can see: recent check-ins, emergency calls and conversations.",
            recentCheckins: "Recent check-ins",
            recentChats: "Recent conversations",
            noData: "Nothing here yet.",
            settingsTitle: "Settings",
            settingsSub: "Account, voice, preferences and local data.",
            account: "Account",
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
            voice: "Voice reading",
            feedback: "Feedback",
            rating: "Rating",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            methodTitle: "AI methods used",
            about: "About this build",
            residentsTitle: "Resident management",
            residentsSub: "Community residents on this device. Administrators can add, edit and remove profiles.",
            addResident: "Add resident",
            residentName: "Name",
            residentAge: "Age",
            residentRoom: "Room",
            residentPhone: "Contact phone",
            editResident: "Edit resident",
            residentDeleted: "Resident removed",
            residentSaved: "Resident saved",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Family member",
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
            guestNote: "Sign in to save reminders",
            createdAt: "Created",
            welcomeUser: "Signed in as",
            reminderTitle: "Time for your medicine",
            reminderBody: "Please take it with warm water. I will read it again if you need.",
            reminderOk: "I took it",
            reminderLater: "Remind me in 10 min",
            laterDone: "Okay, I will remind you again in 10 minutes.",
            useMyVoice: "Read replies aloud",
            greetingMorning: "Good morning",
            greetingAfternoon: "Good afternoon",
            greetingEvening: "Good evening",
            overdue: "Due now",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navHome: "首页",
            navMeds: "用药管理",
            navChat: "聊天",
            navSOS: "紧急呼救",
            navCheckin: "健康打卡",
            navFamily: "家属视图",
            navHistory: "历史记录",
            navSettings: "设置",
            historyTitle: "历史记录",
            historySub: "把聊天、打卡与呼救事件放在一条时间线上。",
            navAdmin: "管理",
            navResidents: "居民管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            authTitle: "一个安静、可靠的日常陪伴者。",
            authSub: "大按钮、语音答复、用药提醒、一按即达的紧急呼救。全部计算都在这台电脑上完成。",
            authPoint1: "懂方言的对话：朴素贝叶斯判断你想做什么",
            authPoint2: "用药到点弹窗 + 语音播报",
            authPoint3: "一键呼救，带着联系人与定位说明",
            homeTitle: "很高兴见到你",
            age: "年龄",
            years: "岁",
            room: "房号",
            conditions: "慢病",
            quickMeds: "该吃药了",
            quickChat: "想说话",
            quickCheckin: "健康打卡",
            quickSOS: "紧急呼救",
            quickMedsDesc: "看看今天的药和时间",
            quickChatDesc: "说话或打字都行",
            quickCheckinDesc: "血压、睡眠、心情",
            quickSOSDesc: "立即联系第一联系人",
            todaySchedule: "今天的用药",
            nextReminder: "下一次提醒",
            noMeds: "还没有用药提醒",
            noMedsHint: "先到“用药管理”里添加一种药。",
            taken: "已服用",
            notTaken: "待服用",
            markTaken: "标记为已服用",
            medsTitle: "用药提醒",
            medsSub: "添加药品、选择时间和频次，到点会自动弹窗并语音播报。",
            addMed: "添加用药",
            medName: "药品名称",
            medDose: "剂量（如 1 片）",
            medTimes: "时间（逗号分隔，如 08:00,20:00）",
            frequency: "频次",
            note: "备注（可选）",
            save: "保存",
            saving: "保存中…",
            cancel: "取消",
            edit: "修改",
            delete: "删除",
            deleteConfirm: "确定删除这条提醒？",
            deleted: "已删除",
            saved: "已保存",
            nextDue: "下次",
            noTimes: "未设置时间",
            medSaved: "提醒已保存",
            chatTitle: "跟我说说话",
            chatSub: "可以打字也可以说话。方言词先转成普通话，再由朴素贝叶斯判断你需要什么。",
            chatPlaceholder: "说点什么，例如：我有点头晕",
            send: "发送",
            voiceOn: "语音已开",
            voiceOff: "语音已关",
            understood: "理解为",
            intent: "意图",
            confidence: "置信度",
            dialectHit: "方言词",
            normalized: "归一化",
            sentiment: "情感",
            rules: "命中规则",
            emergencyBanner: "识别到紧急情况——首页有红色呼救按钮。",
            quickQuestions: "常见说法",
            clearChat: "清空",
            chatGreeting: "你好呀，我在呢。今天想做点什么？",
            sosTitle: "紧急呼救",
            sosSub: "按下红色按钮，确认后平台记录这次呼救，并显示你的联系人。",
            pressSOS: "呼救",
            sosHint: "按一下就会联系第一联系人并通知社区网格员（演示模拟）。",
            sosConfirm: "现在就发出呼救吗？",
            sosSending: "正在呼叫…",
            sosSent: "呼救已记录",
            sosResult: "紧急信息卡",
            contacts: "紧急联系人",
            location: "定位说明",
            steps: "现在该做什么",
            sosHistory: "最近的呼救",
            noSOS: "还没有呼救记录。",
            call: "拨打",
            checkinTitle: "健康打卡",
            checkinSub: "量完再记，趋势图能看出这几天是在变好还是变差。",
            systolic: "收缩压（高压）",
            diastolic: "舒张压（低压）",
            sleepHours: "睡眠（小时）",
            mood: "今天心情",
            moodGood: "不错",
            moodOk: "一般",
            moodLow: "低落",
            noteLabel: "还有什么想说的（可选）",
            submitCheckin: "记录今天",
            recording: "记录中…",
            advice: "建议",
            trendBP: "血压趋势",
            trendSleep: "睡眠趋势",
            recent: "最近记录",
            avgSys: "平均收缩压",
            avgDia: "平均舒张压",
            avgSleep: "平均睡眠",
            count: "记录条数",
            noCheckin: "还没有记录。填好表再点“记录今天”。",
            familyTitle: "家属视图",
            familySub: "家属联系人能看到的内容：最近打卡、呼救记录和聊天摘要。",
            recentCheckins: "最近打卡",
            recentChats: "最近聊天",
            noData: "暂无记录。",
            settingsTitle: "设置",
            settingsSub: "账号、语音、偏好与本地数据。",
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
            voice: "语音朗读",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            residentsTitle: "居民管理",
            residentsSub: "本机登记的社区老人档案，管理员可以新增、修改、删除。",
            addResident: "新增居民",
            residentName: "姓名",
            residentAge: "年龄",
            residentRoom: "房号",
            residentPhone: "联系人电话",
            editResident: "修改居民",
            residentDeleted: "居民已删除",
            residentSaved: "居民已保存",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "家属",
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
            guestNote: "登录后才能保存提醒",
            createdAt: "创建于",
            welcomeUser: "当前登录",
            reminderTitle: "该吃药了",
            reminderBody: "请用温水送服。需要的话我可以再念一遍。",
            reminderOk: "我已经吃了",
            reminderLater: "10 分钟后再提醒",
            laterDone: "好的，10 分钟后我再提醒你。",
            useMyVoice: "朗读回复",
            greetingMorning: "早上好",
            greetingAfternoon: "下午好",
            greetingEvening: "晚上好",
            overdue: "已到时间",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Elder Care Companion",
                name_zh: "智慧社区养老陪伴机器人",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17851,
                version: "1.0.0",
                accent: "#0284c7",
                accent2: "#f59e0b"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("home");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证中

            // ---------------- 首页 / 用药
            const profile = ref({
                resident: {},
                meds: [],
                today_schedule: [],
                next_reminder: null,
                checkins: [],
                sos: [],
                quick_questions: [],
                frequencies: []
            });  // 档案数据
            const clock = ref("");                                                      // 当前时间字符串
            const dateText = ref("");                                                   // 当前日期字符串
            const voiceOn = ref(true);                                                  // 语音播报开关
            const takenMap = reactive({});                                              // 今日已服用标记 {key:true}
            const reminder = ref(null);                                                 // 当前到点提醒 {med, time}
            const frequentSnooze = ref(0);                                              // 稍后提醒次数
            const medForm = reactive({id: null, name: "", dose: "", times: "08:00", frequency: "daily", note: ""});  // 用药表单
            const medBusy = ref(false);                                                 // 用药保存中
            const medError = ref("");                                                   // 用药表单错误

            // ---------------- 聊天
            const messages = ref([]);                                                   // 聊天记录
            const chatInput = ref("");                                                  // 输入框
            const chatBusy = ref(false);                                                // 回复中
            const chatBox = ref(null);                                                  // 滚动容器
            const lastAnalysis = ref(null);                                             // 最近一次意图分析

            // ---------------- 呼救
            const sosBusy = ref(false);                                                 // 呼救中
            const sosResult = ref(null);                                                // 呼救结果
            const sosHistory = ref([]);                                                 // 呼救历史

            // ---------------- 健康打卡
            const checkinForm = reactive({systolic: 128, diastolic: 78, sleep_hours: 7, mood: "ok", note: ""});  // 打卡表单
            const checkinBusy = ref(false);                                             // 提交中
            const checkinResult = ref(null);                                            // 打卡结果与建议
            const trend = ref({labels: [], systolic: [], diastolic: [], sleep: []});   // 趋势数据
            const checkinSummary = ref({sys_avg: 0, dia_avg: 0, sleep_avg: 0, count: 0});  // 汇总
            const checkinItems = ref([]);                                               // 打卡列表
            const checkinError = ref("");                                               // 表单错误

            // ---------------- 家属 / 管理
            const family = ref(null);                                                   // 家属视图数据
            const residents = ref([]);                                                  // 居民列表
            const residentsBusy = ref(false);                                            // 居民列表加载中
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ---------------- 翻译与计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 双语二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                      // 按语言
            };
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    home: "homeTitle",
                    meds: "medsTitle",
                    chat: "chatTitle",
                    sos: "sosTitle",
                    checkin: "checkinTitle",
                    family: "familyTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    residents: "residentsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "homeTitle");                                  // 返回
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{                                                          // 第一组
                    label: t("navHome"),                                                     // 分组名
                    items: [                                                                // 项目
                        {id: "home", icon: "⌂", key: "navHome"},                             // 首页
                        {id: "meds", icon: "✚", key: "navMeds"},                             // 用药
                        {id: "chat", icon: "◈", key: "navChat"},                             // 聊天
                        {id: "checkin", icon: "◔", key: "navCheckin"},                       // 打卡
                        {id: "sos", icon: "☎", key: "navSOS"},                               // 呼救
                        {id: "family", icon: "☷", key: "navFamily"},                         // 家属
                        {id: "history", icon: "◷", key: "navHistory"},                       // 历史
                    ],                                                                      // 结束
                }];                                                                       // 结束
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                if (user.value && user.value.role === "admin") {                           // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [                             // 管理组
                            {id: "residents", icon: "☰", key: "navResidents"},                    // 居民
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "≡", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◍", key: "navStats"},                           // 统计
                        ]
                    });                                                                   // 结束
                }
                return groups;                                                            // 返回
            });
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const resident = computed(function () {
                return profile.value.resident || {};
            });  // 居民
            const residentName = computed(function () {
                return localText(resident.value.name_en, resident.value.name_zh) || "-";
            });  // 居民姓名
            const conditions = computed(function () {                                    // 慢病列表
                return lang.value === "zh" ? (resident.value.conditions_zh || []) : (resident.value.conditions_en || []);  // 按语言
            });
            const greeting = computed(function () {                                      // 问候语
                const h = new Date().getHours();                                            // 当前小时
                if (h < 11) {
                    return t("greetingMorning") + "，" + residentName.value;
                }     // 早上
                if (h < 18) {
                    return t("greetingAfternoon") + "，" + residentName.value;
                }   // 下午
                return t("greetingEvening") + "，" + residentName.value;                     // 晚上
            });
            const nextReminderText = computed(function () {                              // 下一次提醒文本
                return profile.value.next_reminder || "-";                                  // 没有则横线
            });
            const sortedSchedule = computed(function () {                                // 今日用药（带已服用标记）
                return (profile.value.today_schedule || []).map(function (s) {              // 逐条
                    const key = s.med_id + "-" + s.time + "-" + dateText.value;                // 唯一键
                    return {...s, key: key, taken: !!takenMap[key]};                        // 附加状态
                });
            });
            const medsList = computed(function () {
                return profile.value.meds || [];
            });   // 用药列表
            const freqOptions = computed(function () {
                return profile.value.frequencies || [];
            });  // 频次选项
            const quickQuestions = computed(function () {
                return profile.value.quick_questions || [];
            });  // 快捷提问
            const intents = computed(function () {
                return profile.value.intents || [];
            });  // 意图列表
            const probRows = computed(function () {                                       // 意图概率行（按概率降序）
                if (!lastAnalysis.value) {
                    return [];
                }                                    // 无分析
                const probs = lastAnalysis.value.intent.probs || {};                        // 概率表
                const rows = intents.value.map(function (it) {
                    return {id: it.id, label: localText(it.en, it.zh), value: probs[it.id] || 0};
                });  // 组装
                rows.sort(function (a, b) {
                    return b.value - a.value;
                });                   // 降序
                return rows;                                                               // 返回
            });
            const trendLabels = computed(function () {
                return trend.value.labels || [];
            });  // 趋势标签
            const bpChart = computed(function () {                                       // 血压趋势图
                return UI.lineChart(trend.value.systolic || [], {
                    width: 560,
                    height: 210,
                    labels: trend.value.labels || [],
                    decimals: 0
                });  // 收缩压曲线
            });
            const sleepChart = computed(function () {                                    // 睡眠趋势图
                return UI.lineChart(trend.value.sleep || [], {
                    width: 560,
                    height: 210,
                    labels: trend.value.labels || [],
                    decimals: 1
                });  // 睡眠曲线
            });
            const timeline = computed(function () {                                      // 历史时间线（聊天 + 打卡 + 呼救）
                if (!family.value) {
                    return [];
                }                                          // 无数据
                const rows = [];                                                           // 结果
                (family.value.chats || []).forEach(function (c) {                           // 聊天
                    rows.push({
                        key: "chat-" + c.at + "-" + c.message, kind: "chat", at: c.at,  // 记录
                        text: c.message, meta: c.intent
                    });                          // 文本与意图
                });
                (family.value.checkins || []).forEach(function (c) {                        // 打卡
                    rows.push({
                        key: "ck-" + c.created_at, kind: "checkin", at: c.created_at,    // 记录
                        text: c.systolic + "/" + c.diastolic + " mmHg", meta: c.sleep_hours + " h"
                    });  // 文本
                });
                (family.value.sos || []).forEach(function (s) {                             // 呼救
                    rows.push({key: "sos-" + s.id, kind: "sos", at: s.at, text: s.reason || "SOS", meta: ""});  // 记录
                });
                rows.sort(function (a, b) {
                    return a.at < b.at ? 1 : -1;
                });                 // 最新在前
                return rows;                                                                // 返回
            });

            // ---------------- 工具
            function toggleLang() {                                                      // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                    // 记住
                document.documentElement.setAttribute("lang", lang.value);                  // 更新 html lang
            }

            function toggleTheme() {                                                     // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                  // 应用
            }

            function toggleVoice() {                                                     // 切换语音
                voiceOn.value = !voiceOn.value;                                            // 取反
                if (!voiceOn.value && window.speechSynthesis) {
                    window.speechSynthesis.cancel();
                }  // 关闭时立即停止
                UI.toast(voiceOn.value ? t("voiceOn") : t("voiceOff"), "ok");              // 提示
            }

            function speak(text) {                                                       // 语音播报
                if (!voiceOn.value || !text || !window.speechSynthesis) {
                    return;
                }        // 关闭或无支持
                try {
                    window.speechSynthesis.cancel();                                         // 打断上一条
                    const utter = new SpeechSynthesisUtterance(text);                        // 构造语音
                    utter.lang = lang.value === "zh" ? "zh-CN" : "en-US";                    // 语言
                    utter.rate = 0.92;                                                       // 放慢一点，老人听得清
                    utter.pitch = 1.0;                                                       // 正常音高
                    window.speechSynthesis.speak(utter);                                     // 播放
                } catch (e) { /* 浏览器不支持时静默 */
                }
            }

            function go(target) {                                                        // 页面跳转
                page.value = target;                                                       // 切换
                if (target === "meds" || target === "home") {
                    loadProfile();
                }              // 刷新档案
                if (target === "checkin") {
                    loadCheckins();
                }                              // 打卡
                if (target === "family") {
                    loadFamily();
                }                                 // 家属视图
                if (target === "history") {
                    loadFamily();
                }                                // 历史复用家属视图接口
                if (target === "sos") {
                    loadProfile();
                }                                   // 呼救页需要联系人
                if (target === "residents") {
                    loadResidents();
                }                           // 居民
                if (target === "users") {
                    loadUsers();
                }                                   // 用户
                if (target === "audit") {
                    loadAudit();
                }                                   // 审计
                if (target === "stats") {
                    loadStats();
                }                                   // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function hexToSoft(hex) {                                                    // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(2,132,199,0.14)";
                }                                 // 默认蓝
                const n = parseInt(m[1], 16);                                              // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            function fmtSent(score) {                                                    // 情感分显示
                const v = Number(score) || 0;                                              // 转数字
                return (v > 0 ? "+" : "") + v.toFixed(2);                                  // 带符号两位小数
            }

            function moodLabel(mood) {                                                   // 心情 -> 显示名
                if (mood === "good") {
                    return t("moodGood");
                }                             // 好
                if (mood === "low") {
                    return t("moodLow");
                }                               // 低落
                return t("moodOk");                                                        // 一般
            }

            function updateClock() {                                                     // 刷新时钟
                const now = new Date();                                                    // 当前时间
                const hh = String(now.getHours()).padStart(2, "0");                        // 时
                const mm = String(now.getMinutes()).padStart(2, "0");                      // 分
                clock.value = hh + ":" + mm;                                               // 显示到分钟
                dateText.value = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");  // 日期
            }

            // ---------------- 认证
            async function submitAuth() {                                                // 登录 / 注册
                if (!authForm.username.trim() || authForm.password.length < 6) {           // 校验
                    UI.toast(lang.value === "zh" ? "用户名必填，密码至少 6 位" : "Username required, password at least 6 characters", "warn");  // 提示
                    return;                                                                  // 结束
                }
                authBusy.value = true;                                                     // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 路径
                    const body = authMode.value === "login"                                  // 登录体
                        ? {username: authForm.username, password: authForm.password}          // 两字段
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                 // 保存令牌
                    await afterLogin(data.user);                                             // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    authBusy.value = false;
                }                                        // 收尾
            }

            async function afterLogin(userData) {                                        // 登录后初始化
                user.value = userData;                                                     // 保存用户
                page.value = "home";                                                       // 回首页
                await Promise.all([loadProfile(), loadCheckins()]);                        // 并行加载
                messages.value = [{role: "bot", text: t("chatGreeting")}];               // 欢迎语
            }

            async function logout() {                                                    // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }     // 通知后端
                UI.setToken("");                                                           // 清令牌
                user.value = null;                                                         // 清用户
                messages.value = [];                                                       // 清聊天
                profile.value = {resident: {}, meds: [], today_schedule: []};             // 清档案
            }

            function handleUnauthorized() {                                              // 401
                user.value = null;                                                         // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                          // 提示
            }

            // ---------------- 档案与用药
            async function loadProfile() {                                               // 加载档案
                try {
                    profile.value = await UI.get("/api/engine/profile");                     // 请求
                    sosHistory.value = profile.value.sos || [];                              // 呼救历史
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function resetMedForm() {                                                    // 清空用药表单
                medForm.id = null;                                                         // 清 id（新增模式）
                medForm.name = "";
                medForm.dose = "";                                      // 清名称剂量
                medForm.times = "08:00";
                medForm.frequency = "daily";
                medForm.note = "";    // 默认值
                medError.value = "";                                                       // 清错误
            }

            function editMed(m) {                                                        // 进入编辑
                medForm.id = m.id;                                                         // id
                medForm.name = m.name;
                medForm.dose = m.dose;                              // 名称剂量
                medForm.times = (m.times || []).join(",");                                  // 时间
                medForm.frequency = m.frequency;
                medForm.note = m.note || "";               // 频次备注
                medError.value = "";                                                       // 清错误
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到表单
            }

            async function saveMed() {                                                   // 保存用药（新增或修改）
                if (!medForm.name.trim()) {
                    medError.value = t("medName");
                    return;
                }        // 校验名称
                if (!medForm.dose.trim()) {
                    medError.value = t("medDose");
                    return;
                }        // 校验剂量
                const times = medForm.times.split(",").map(function (s) {
                    return s.trim();
                }).filter(Boolean);  // 拆时间
                if (!times.length) {
                    medError.value = t("medTimes");
                    return;
                }               // 至少一个
                medBusy.value = true;                                                       // 忙碌
                try {
                    const body = {
                        name: medForm.name,
                        dose: medForm.dose,
                        times: times,
                        frequency: medForm.frequency,
                        note: medForm.note
                    };  // 请求体
                    if (medForm.id) {                                                         // 修改
                        await UI.patch("/api/engine/meds/" + medForm.id, body);                 // PATCH
                    } else {                                                                  // 新增
                        await UI.post("/api/engine/meds", body);                                // POST
                    }
                    resetMedForm();                                                           // 清表单
                    await loadProfile();                                                      // 刷新
                    UI.toast(t("medSaved"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    medBusy.value = false;
                }                                          // 收尾
            }

            async function deleteMed(m) {                                                // 删除用药
                const ok = await UI.confirm(t("delete"), t("deleteConfirm"));               // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/engine/meds/" + m.id);                                // 删除
                    await loadProfile();                                                      // 刷新
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function markTaken(item) {                                                   // 标记已服用
                takenMap[item.key] = true;                                                 // 本地标记
                UI.toast(t("taken"), "ok");                                                // 提示
            }

            function checkReminders() {                                                  // 定时检查是否到点
                const now = new Date();                                                    // 当前时间
                const hhmm = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");  // 当前时刻
                const schedule = profile.value.today_schedule || [];                        // 今日计划
                for (let i = 0; i < schedule.length; i++) {                                 // 逐条
                    const item = schedule[i];                                                 // 一条计划
                    const key = item.med_id + "-" + item.time + "-" + dateText.value;         // 唯一键
                    if (item.time === hhmm && !takenMap[key] && !reminder.value) {            // 到点且未提醒
                        reminder.value = {med: item, key: key, time: item.time};              // 弹窗
                        speak(t("reminderTitle") + "，" + item.name + "，" + item.dose);         // 语音播报
                        break;                                                                  // 一次只提醒一条
                    }
                }
            }

            function closeReminder(taken) {                                              // 关闭提醒
                if (!reminder.value) {
                    return;
                }                                           // 无提醒
                if (taken) {
                    takenMap[reminder.value.key] = true;
                }                        // 记为已服用
                speak(t("reminderBody"));                                                   // 播报提示
                reminder.value = null;                                                     // 关闭弹窗
            }

            function snoozeReminder() {                                                  // 稍后提醒
                if (!reminder.value) {
                    return;
                }                                           // 无提醒
                const med = reminder.value.med;                                            // 保存药品
                reminder.value = null;                                                     // 先关闭
                frequentSnooze.value += 1;                                                 // 计数
                UI.toast(t("laterDone"), "ok");                                            // 提示
                setTimeout(function () {                                                   // 10 分钟后重新弹（演示用较短的定时器逻辑）
                    reminder.value = {
                        med: med,
                        key: med.med_id + "-" + med.time + "-" + dateText.value,
                        time: med.time
                    };  // 重新弹出
                    speak(t("reminderTitle"));                                                // 再次播报
                }, 10 * 60 * 1000);                                                        // 10 分钟
            }

            // ---------------- 聊天
            async function sendChat(text) {                                              // 发送消息
                const message = (text !== undefined ? text : chatInput.value).trim();       // 取文本
                if (!message || chatBusy.value) {
                    return;
                }                                // 空或忙碌
                messages.value.push({role: "me", text: message});                         // 用户消息
                chatInput.value = "";                                                      // 清输入
                chatBusy.value = true;                                                     // 忙碌
                scrollChat();                                                              // 滚动
                try {
                    const data = await UI.post("/api/engine/chat", {message: message});      // 请求
                    lastAnalysis.value = data;                                               // 保存分析
                    messages.value.push({role: "bot", text: localText(data.reply_en, data.reply_zh), data: data});  // 机器人回复
                    speak(localText(data.reply_en, data.reply_zh));                          // 朗读
                    scrollChat();                                                            // 滚动
                } catch (e) {
                    messages.value.push({role: "bot", text: "Error: " + e.message});        // 显示错误
                } finally {
                    chatBusy.value = false;
                }                                       // 收尾
            }

            function scrollChat() {                                                      // 聊天滚到底
                nextTick(function () {
                    if (chatBox.value) {
                        chatBox.value.scrollTop = chatBox.value.scrollHeight;
                    }  // 设置滚动位置
                });
            }

            function clearChat() {                                                       // 清空聊天
                messages.value = [{role: "bot", text: t("chatGreeting")}];                // 重置为欢迎语
                lastAnalysis.value = null;                                                 // 清分析
            }

            // ---------------- 呼救
            async function sendSOS() {                                                   // 发起呼救
                const ok = await UI.confirm(t("sosTitle"), t("sosConfirm"), t("pressSOS"));  // 二次确认
                if (!ok) {
                    return;
                }                                                       // 取消
                sosBusy.value = true;                                                      // 忙碌
                try {
                    sosResult.value = await UI.post("/api/engine/sos", {reason: "resident pressed SOS"});  // 请求
                    speak(lang.value === "zh" ? "已经通知你的家人，请不要走动。" : "Your family has been notified. Please stay where you are.");  // 语音提示
                    await loadProfile();                                                     // 刷新历史
                    UI.toast(t("sosSent"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    sosBusy.value = false;
                }                                         // 收尾
            }

            // ---------------- 健康打卡
            async function loadCheckins() {                                              // 加载打卡
                try {
                    const data = await UI.get("/api/engine/checkin");                        // 请求
                    trend.value = data.trend || {labels: [], systolic: [], diastolic: [], sleep: []};  // 趋势
                    checkinSummary.value = data.summary || {};                                // 汇总
                    checkinItems.value = data.items || [];                                    // 列表
                } catch (e) { /* 未登录时静默 */
                }
            }

            async function submitCheckin() {                                             // 提交打卡
                const sys = Number(checkinForm.systolic);                                  // 收缩压
                const dia = Number(checkinForm.diastolic);                                 // 舒张压
                const slp = Number(checkinForm.sleep_hours);                               // 睡眠
                if (!(sys >= 60 && sys <= 250) || !(dia >= 30 && dia <= 160)) {             // 血压范围
                    checkinError.value = lang.value === "zh" ? "血压数值超出合理范围" : "Blood pressure out of range";  // 错误
                    return;                                                                  // 结束
                }
                if (sys <= dia) {                                                          // 收缩压必须大于舒张压
                    checkinError.value = lang.value === "zh" ? "收缩压应大于舒张压" : "Systolic must be greater than diastolic";  // 错误
                    return;                                                                  // 结束
                }
                if (!(slp >= 0 && slp <= 24)) {                                            // 睡眠范围
                    checkinError.value = lang.value === "zh" ? "睡眠需在 0~24 小时之间" : "Sleep must be 0-24 hours";  // 错误
                    return;                                                                  // 结束
                }
                checkinError.value = "";                                                   // 清错误
                checkinBusy.value = true;                                                  // 忙碌
                try {
                    checkinResult.value = await UI.post("/api/engine/checkin", {              // 请求
                        systolic: sys, diastolic: dia, sleep_hours: slp, mood: checkinForm.mood, note: checkinForm.note,  // 表单
                    });
                    trend.value = checkinResult.value.trend || trend.value;                   // 更新趋势
                    await loadCheckins();                                                    // 刷新列表
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    checkinBusy.value = false;
                }                                     // 收尾
            }

            // ---------------- 家属视图
            async function loadFamily() {                                                // 加载家属视图
                try {
                    family.value = await UI.get("/api/engine/family");                        // 请求
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 改密码
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                 // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                     // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端：居民
            async function loadResidents() {                                             // 居民列表
                residentsBusy.value = true;                                                // 忙碌
                try {
                    const data = await UI.get("/api/engine/residents");                      // 请求
                    residents.value = data.residents || [];                                  // 列表
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    residentsBusy.value = false;
                }                                   // 收尾
            }

            async function addResident() {                                               // 新增居民
                const payload = {name_zh: "", age: 75, room: "", phone: "", contact_name: ""};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("addResident"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("residentName") + '</label><input class="input" id="r-name" /></div>' +
                        '<div class="field"><label class="label">' + t("residentAge") + '</label><input class="input" id="r-age" type="number" value="75" /></div>' +
                        '<div class="field"><label class="label">' + t("residentRoom") + '</label><input class="input" id="r-room" placeholder="3 号楼 302" /></div>' +
                        '<div class="field"><label class="label">' + t("residentPhone") + '</label><input class="input" id="r-phone" placeholder="138-0000-0000" /></div>' +
                        '<div class="field"><label class="label">' + t("residentName") + ' / contact</label><input class="input" id="r-contact" /></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("save"), kind: "primary",                          // 保存
                            onClick: function (box) {                                            // 读取
                                payload.name_zh = box.querySelector("#r-name").value;               // 姓名
                                payload.age = box.querySelector("#r-age").value;                    // 年龄
                                payload.room = box.querySelector("#r-room").value;                  // 房号
                                payload.phone = box.querySelector("#r-phone").value;                // 电话
                                payload.contact_name = box.querySelector("#r-contact").value;       // 联系人
                            }
                        },                                                                 // 结束
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                               // 取消
                try {
                    await UI.post("/api/engine/residents", payload);                         // 请求
                    await loadResidents();                                                   // 刷新
                    UI.toast(t("residentSaved"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function editResident(r) {                                             // 修改居民
                const payload = {
                    name_zh: r.name_zh,
                    room: r.room,
                    age: r.age,
                    phone: (r.contacts && r.contacts[0] && r.contacts[0].phone) || ""
                };  // 初值
                const id = await UI.modal({                                                // 弹窗
                    title: t("editResident"),                                                // 标题
                    html: '<div class="field"><label class="label">' + t("residentName") + '</label><input class="input" id="e-name" value="' + UI.escape(payload.name_zh) + '" /></div>' +
                        '<div class="field"><label class="label">' + t("residentAge") + '</label><input class="input" id="e-age" type="number" value="' + UI.escape(payload.age) + '" /></div>' +
                        '<div class="field"><label class="label">' + t("residentRoom") + '</label><input class="input" id="e-room" value="' + UI.escape(payload.room) + '" /></div>' +
                        '<div class="field"><label class="label">' + t("residentPhone") + '</label><input class="input" id="e-phone" value="' + UI.escape(payload.phone) + '" /></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("save"), kind: "primary",                          // 保存
                            onClick: function (box) {                                            // 读取
                                payload.name_zh = box.querySelector("#e-name").value;               // 姓名
                                payload.age = box.querySelector("#e-age").value;                    // 年龄
                                payload.room = box.querySelector("#e-room").value;                  // 房号
                                payload.phone = box.querySelector("#e-phone").value;                // 电话
                            }
                        },                                                                 // 结束
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                               // 取消
                try {
                    await UI.patch("/api/engine/residents/" + r.id, payload);                // 请求
                    await loadResidents();                                                   // 刷新
                    UI.toast(t("residentSaved"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteResident(r) {                                           // 删除居民
                const ok = await UI.confirm(t("delete"), t("delete") + " " + r.name_zh + "?");  // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/engine/residents/" + r.id);                           // 请求
                    await loadResidents();                                                   // 刷新
                    UI.toast(t("residentDeleted"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 管理端：用户 / 审计 / 统计
            async function loadUsers() {                                                 // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                           // 请求
                    users.value = data.users;                                                // 用户
                    userStats.value = data.stats;                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function createUser() {                                                // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [                                                               // 按钮
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                    // 确认
                            onClick: function (box) {                                            // 读取
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;      // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            }
                        },                                                                 // 结束
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                               // 取消
                try {
                    await UI.post("/api/admin/users", payload);                              // 请求
                    UI.toast(t("userCreated"), "ok");                                        // 提示
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function toggleActive(u) {                                             // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function resetUserPassword(u) {                                        // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");        // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});  // 请求
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteUser(u) {                                               // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));          // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }          // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            async function exportAudit() {                                               // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 请求
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                        // 下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                // 错误
            }

            function actionBars() {                                                      // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                    // 画图
            }

            // ---------------- 生命周期
            let timerId = null;                                                          // 定时器句柄
            onMounted(async function () {                                                // 挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 401 回调
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                 // 语言
                updateClock();                                                             // 立即显示时间
                timerId = setInterval(function () {                                        // 每 15 秒刷新
                    updateClock();                                                           // 刷时钟
                    checkReminders();                                                        // 检查用药
                }, 15000);                                                                 // 间隔
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#0284c7");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效清理
                }
            });
            onUnmounted(function () {                                                    // 卸载
                if (timerId) {
                    clearInterval(timerId);
                }                                   // 清除定时器
                if (window.speechSynthesis) {
                    window.speechSynthesis.cancel();
                }           // 停止语音
            });

            // ---------------- 暴露给模板
            return {                                                                     // setup 返回
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                profile, clock, dateText, voiceOn, reminder, medForm, medBusy, medError,    // 首页与用药
                messages, chatInput, chatBusy, chatBox, lastAnalysis,                       // 聊天
                sosBusy, sosResult, sosHistory,                                             // 呼救
                checkinForm, checkinBusy, checkinResult, checkinError, checkinItems,        // 打卡
                family, residents, residentsBusy, users, userStats, audit, stats,            // 家属与管理
                pwdForm, feedback,                                                          // 设置
                pageTitle, navGroups, isAdmin, resident, residentName, conditions, greeting,  // 计算属性
                nextReminderText, sortedSchedule, medsList, freqOptions, quickQuestions,     // 首页数据
                intents, probRows, trend, trendLabels, bpChart, sleepChart, checkinSummary,   // 图表
                timeline,                                                                    // 历史时间线
                toggleLang, toggleTheme, toggleVoice, speak, go, initials, localText,        // 工具
                fmtSent, moodLabel,                                                         // 小工具
                submitAuth, logout, loadProfile, resetMedForm, editMed, saveMed, deleteMed,  // 认证与用药
                markTaken, closeReminder, snoozeReminder,                                    // 提醒
                sendChat, clearChat, sendSOS, loadCheckins, submitCheckin, loadFamily,       // 聊天 / 呼救 / 打卡
                updatePassword, submitFeedback,                                              // 设置
                loadResidents, addResident, editResident, deleteResident,                    // 居民管理
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,          // 用户管理
                loadAudit, exportAudit, loadStats, actionBars,                               // 审计与统计
            };                                                                          // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">EC</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 21</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('chatSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('medsSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('sosSub') }}</span></div></div>
      </div>
      <div class="tag-list mt-24">
        <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ localText(m.en, m.zh) }}</span>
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
      <div class="brand-mark">EC</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 21 · Care</div>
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
      <span class="chip">{{ t('welcomeUser') }} {{ user.username }}</span>
      <button class="btn sm ghost" @click="toggleVoice">{{ voiceOn ? t('voiceOn') : t('voiceOff') }}</button>
    </header>

    <main class="content">
      <!-- ================= 首页 ================= -->
      <section v-if="page === 'home'" class="fade-in">
        <div class="home-hero">
          <div style="min-width:190px">
            <div class="home-clock">{{ clock }}</div>
            <div class="home-date">{{ dateText }}</div>
          </div>
          <div style="flex:1;min-width:220px">
            <div class="home-greet">{{ greeting }}</div>
            <div class="home-sub">{{ t('age') }} {{ resident.age }} {{ t('years') }} · {{ t('room') }} {{ resident.room }}</div>
            <div class="row wrap mt-8">
              <span class="chip" v-for="(c, i) in conditions" :key="i">{{ c }}</span>
            </div>
          </div>
          <div class="row wrap">
            <button class="btn big" @click="go('chat')">{{ t('quickChat') }}</button>
            <button class="btn big primary" @click="go('meds')">{{ t('quickMeds') }}</button>
          </div>
        </div>

        <div class="quick-grid">
          <div class="quick-tile" @click="go('meds')">
            <span class="ico">✚</span>
            <div class="name">{{ t('quickMeds') }}</div>
            <div class="desc">{{ t('quickMedsDesc') }}</div>
          </div>
          <div class="quick-tile" @click="go('chat')">
            <span class="ico">◈</span>
            <div class="name">{{ t('quickChat') }}</div>
            <div class="desc">{{ t('quickChatDesc') }}</div>
          </div>
          <div class="quick-tile" @click="go('checkin')">
            <span class="ico">◔</span>
            <div class="name">{{ t('quickCheckin') }}</div>
            <div class="desc">{{ t('quickCheckinDesc') }}</div>
          </div>
          <div class="quick-tile" @click="go('sos')">
            <span class="ico">☎</span>
            <div class="name">{{ t('quickSOS') }}</div>
            <div class="desc">{{ t('quickSOSDesc') }}</div>
          </div>
        </div>

        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('todaySchedule') }}</div>
              <div class="spacer"></div>
              <span class="chip">{{ t('nextReminder') }} {{ nextReminderText }}</span>
            </div>
            <div class="empty" v-if="!sortedSchedule.length">
              <div class="big">✚</div>
              <div class="bold">{{ t('noMeds') }}</div>
              <div class="small">{{ t('noMedsHint') }}</div>
              <button class="btn primary mt-12" @click="go('meds')">{{ t('addMed') }}</button>
            </div>
            <div v-else>
              <div class="med-card" v-for="s in sortedSchedule" :key="s.key">
                <div class="between">
                  <div>
                    <div class="med-name">{{ s.name }} <span class="med-dose">{{ s.dose }}</span></div>
                    <div class="mt-8"><span class="time-pill">{{ s.time }}</span><span class="chip" :class="s.taken ? 'ok' : 'warn'">{{ s.taken ? t('taken') : t('notTaken') }}</span></div>
                  </div>
                  <button class="btn sm" v-if="!s.taken" @click="markTaken(s)">{{ t('markTaken') }}</button>
                </div>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="sos-panel">
              <div class="card-title mb-8">{{ t('sosTitle') }}</div>
              <button class="sos-btn" @click="go('sos')">{{ t('pressSOS') }}</button>
              <div class="sos-hint">{{ t('sosHint') }}</div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('recentCheckins') }}</div>
              <div class="empty" v-if="!profile.checkins || !profile.checkins.length"><div class="small">{{ t('noData') }}</div></div>
              <div v-else>
                <div class="family-item" v-for="c in profile.checkins.slice(-4)" :key="c.id || c.created_at">
                  <span class="ts">{{ UI.fmtDate(c.created_at) }}</span>
                  <span>{{ c.systolic }}/{{ c.diastolic }} · {{ c.sleep_hours }}h · {{ moodLabel(c.mood) }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 用药管理 ================= -->
      <section v-if="page === 'meds'" class="fade-in">
        <div class="page-head"><h2>{{ t('medsTitle') }}</h2><p>{{ t('medsSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('navMeds') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="resetMedForm">{{ t('addMed') }}</button>
            </div>
            <div class="empty" v-if="!medsList.length">
              <div class="big">✚</div>
              <div class="bold">{{ t('noMeds') }}</div>
              <div class="small">{{ t('noMedsHint') }}</div>
            </div>
            <div v-else>
              <div class="med-card" v-for="m in medsList" :key="m.id">
                <div class="between">
                  <div>
                    <div class="med-name">{{ m.name }} <span class="med-dose">{{ m.dose }}</span></div>
                    <div class="mt-8">
                      <span class="time-pill" v-for="tt in m.times" :key="tt">{{ tt }}</span>
                      <span class="chip">{{ localText(m.frequency_en, m.frequency_zh) }}</span>
                      <span class="chip">{{ t('nextDue') }} {{ m.next_due || '-' }}</span>
                    </div>
                    <div class="small faint mt-8" v-if="m.note">{{ m.note }}</div>
                  </div>
                  <div class="row">
                    <button class="btn sm ghost" @click="editMed(m)">{{ t('edit') }}</button>
                    <button class="btn sm danger" @click="deleteMed(m)">{{ t('delete') }}</button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card-title mb-8">{{ medForm.id ? t('edit') : t('addMed') }}</div>
            <div class="field">
              <label class="label">{{ t('medName') }}</label>
              <input class="input" v-model="medForm.name" placeholder="苯磺酸氨氯地平" />
            </div>
            <div class="field">
              <label class="label">{{ t('medDose') }}</label>
              <input class="input" v-model="medForm.dose" :placeholder="lang === 'zh' ? '1 片' : '1 tablet'" />
            </div>
            <div class="field">
              <label class="label">{{ t('medTimes') }}</label>
              <input class="input" v-model="medForm.times" placeholder="08:00,20:00" />
            </div>
            <div class="field">
              <label class="label">{{ t('frequency') }}</label>
              <select class="select" v-model="medForm.frequency">
                <option v-for="f in freqOptions" :key="f.id" :value="f.id">{{ localText(f.en, f.zh) }}</option>
              </select>
            </div>
            <div class="field">
              <label class="label">{{ t('note') }}</label>
              <input class="input" v-model="medForm.note" :placeholder="lang === 'zh' ? '饭后服用' : 'after meals'" />
            </div>
            <div class="small danger-text mb-8" v-if="medError">{{ medError }}</div>
            <div class="row">
              <button class="btn primary" @click="saveMed" :disabled="medBusy">{{ medBusy ? t('saving') : t('save') }}</button>
              <button class="btn ghost" @click="resetMedForm">{{ t('cancel') }}</button>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('todaySchedule') }}</div>
            <div class="small muted" v-if="!sortedSchedule.length">{{ t('noMeds') }}</div>
            <div class="row wrap" v-else>
              <span class="time-pill" v-for="s in sortedSchedule" :key="s.key">{{ s.time }} {{ s.name }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 聊天 ================= -->
      <section v-if="page === 'chat'" class="fade-in">
        <div class="page-head"><h2>{{ t('chatTitle') }}</h2><p>{{ t('chatSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ localText(meta.name_en, meta.name_zh) }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="toggleVoice">{{ voiceOn ? t('voiceOn') : t('voiceOff') }}</button>
              <button class="btn sm ghost" @click="clearChat">{{ t('clearChat') }}</button>
            </div>
            <div class="elder-chat" ref="chatBox">
              <div v-for="(m, i) in messages" :key="i" style="display:flex;flex-direction:column" :style="{ alignItems: m.role === 'me' ? 'flex-end' : 'flex-start' }">
                <div class="elder-bubble" :class="m.role === 'me' ? 'me' : 'bot'">{{ m.text }}</div>
                <div class="bubble-meta" v-if="m.data">
                  <button class="speak-btn" @click="speak(m.text)">◍ {{ t('useMyVoice') }}</button>
                  <span class="chip accent">{{ t('intent') }}: {{ localText(m.data.intent.intent_en, m.data.intent.intent_zh) }}</span>
                  <span class="chip">{{ t('sentiment') }} {{ fmtSent(m.data.sentiment.score) }}</span>
                  <span class="chip" v-for="(d, j) in m.data.dialect" :key="j">{{ d.dialect }} → {{ d.standard }}</span>
                </div>
              </div>
              <div class="elder-bubble bot" v-if="chatBusy"><span class="typing"><i></i><i></i><i></i></span></div>
            </div>
            <div class="row wrap mt-16">
              <button class="btn sm" v-for="(q, i) in quickQuestions" :key="i" @click="sendChat(localText(q.en, q.zh))">{{ localText(q.en, q.zh) }}</button>
            </div>
            <div class="composer mt-12">
              <input class="input" v-model="chatInput" @keyup.enter="sendChat()" :placeholder="t('chatPlaceholder')" />
              <button class="btn primary big" @click="sendChat()" :disabled="chatBusy">{{ chatBusy ? t('pleaseWait') : t('send') }}</button>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('understood') }}</div>
              <div class="empty" v-if="!lastAnalysis"><div class="small">{{ t('chatGreeting') }}</div></div>
              <div v-else>
                <div class="row wrap mb-8">
                  <span class="chip accent">{{ t('intent') }}: {{ localText(lastAnalysis.intent.intent_en, lastAnalysis.intent.intent_zh) }}</span>
                  <span class="chip">{{ t('confidence') }} {{ Math.round((probRows[0] ? probRows[0].value : 0) * 100) }}%</span>
                  <span class="chip" :class="lastAnalysis.intent.emergency ? 'danger' : 'ok'">{{ lastAnalysis.intent.emergency ? t('navSOS') : t('online') }}</span>
                </div>
                <div class="prob-row" v-for="r in probRows" :key="r.id" :class="{ hit: r.id === lastAnalysis.intent.intent }">
                  <span class="name">{{ r.label }}</span>
                  <div class="bar"><i :style="{ width: (r.value * 100).toFixed(0) + '%' }"></i></div>
                  <span class="right tiny">{{ (r.value * 100).toFixed(1) }}%</span>
                </div>
                <div class="divider"></div>
                <div class="small muted">{{ t('normalized') }}: {{ lastAnalysis.normalized }}</div>
                <div class="small muted mt-8" v-if="lastAnalysis.intent.rules.length">
                  {{ t('rules') }}:
                  <span class="chip warn" v-for="(ru, i) in lastAnalysis.intent.rules" :key="i">{{ localText(ru.en, ru.zh) }}</span>
                </div>
                <div class="small faint mt-8">{{ localText(lastAnalysis.tips_en, lastAnalysis.tips_zh) }}</div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('intent') }}</div>
              <div class="row wrap">
                <span class="chip" v-for="(it, i) in intents" :key="i">{{ localText(it.en, it.zh) }}</span>
              </div>
              <div class="divider"></div>
              <div class="small muted">{{ t('chatSub') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 呼救 ================= -->
      <section v-if="page === 'sos'" class="fade-in">
        <div class="page-head"><h2>{{ t('sosTitle') }}</h2><p>{{ t('sosSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="sos-panel">
              <button class="sos-btn" @click="sendSOS" :disabled="sosBusy">{{ sosBusy ? t('sosSending') : t('pressSOS') }}</button>
              <div class="sos-hint">{{ t('sosHint') }}</div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('contacts') }}</div>
            <div class="contact-row" v-for="(c, i) in (profile.resident.contacts || [])" :key="i">
              <div>
                <div class="bold">{{ localText(c.name_en, c.name_zh) }} · {{ localText(c.relation_en, c.relation_zh) }}</div>
                <div class="mono small faint">{{ c.phone }}</div>
              </div>
              <span class="chip accent">{{ t('call') }}</span>
            </div>
          </div>

          <div class="col">
            <div class="card" v-if="sosResult">
              <div class="card-title mb-8">{{ t('sosResult') }}</div>
              <div class="sos-result">
                <div class="bold">{{ t('sosSent') }} · {{ sosResult.at }}</div>
                <div class="divider"></div>
                <div class="small muted">{{ t('location') }}</div>
                <div class="mt-8">{{ localText(sosResult.location_en, sosResult.location_zh) }}</div>
                <div class="divider"></div>
                <div class="small muted">{{ t('steps') }}</div>
                <div class="advice-item" v-for="(s, i) in (lang === 'zh' ? sosResult.steps_zh : sosResult.steps_en)" :key="i">
                  <span class="chip danger">{{ i + 1 }}</span><span>{{ s }}</span>
                </div>
                <div class="row mt-12">
                  <span class="chip danger">120 · {{ sosResult.hotline }}</span>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('sosHistory') }}</div>
              <div class="empty" v-if="!sosHistory.length"><div class="small">{{ t('noSOS') }}</div></div>
              <div v-else>
                <div class="family-item" v-for="s in sosHistory" :key="s.id">
                  <span class="ts">{{ UI.fmtDate(s.created_at) }}</span>
                  <span>{{ s.reason || '-' }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 健康打卡 ================= -->
      <section v-if="page === 'checkin'" class="fade-in">
        <div class="page-head"><h2>{{ t('checkinTitle') }}</h2><p>{{ t('checkinSub') }}</p></div>
        <div class="grid cols-4 mb-16">
          <div class="stat metric-big"><div class="v">{{ checkinSummary.sys_avg || '-' }}</div><div class="k">{{ t('avgSys') }}</div></div>
          <div class="stat metric-big"><div class="v">{{ checkinSummary.dia_avg || '-' }}</div><div class="k">{{ t('avgDia') }}</div></div>
          <div class="stat metric-big"><div class="v">{{ checkinSummary.sleep_avg || '-' }}</div><div class="k">{{ t('avgSleep') }}</div></div>
          <div class="stat metric-big"><div class="v">{{ checkinSummary.count || 0 }}</div><div class="k">{{ t('count') }}</div></div>
        </div>
        <div class="grid side">
          <div class="card">
            <div class="card-title mb-8">{{ t('checkinTitle') }}</div>
            <div class="row" style="gap:12px">
              <div class="field" style="flex:1">
                <label class="label">{{ t('systolic') }}</label>
                <input class="input" type="number" v-model="checkinForm.systolic" min="60" max="250" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('diastolic') }}</label>
                <input class="input" type="number" v-model="checkinForm.diastolic" min="30" max="160" />
              </div>
              <div class="field" style="flex:1">
                <label class="label">{{ t('sleepHours') }}</label>
                <input class="input" type="number" step="0.5" v-model="checkinForm.sleep_hours" min="0" max="24" />
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('mood') }}</label>
              <div class="mood-picker">
                <button :class="{ on: checkinForm.mood === 'good' }" @click="checkinForm.mood = 'good'">{{ t('moodGood') }}</button>
                <button :class="{ on: checkinForm.mood === 'ok' }" @click="checkinForm.mood = 'ok'">{{ t('moodOk') }}</button>
                <button :class="{ on: checkinForm.mood === 'low' }" @click="checkinForm.mood = 'low'">{{ t('moodLow') }}</button>
              </div>
            </div>
            <div class="field">
              <label class="label">{{ t('noteLabel') }}</label>
              <input class="input" v-model="checkinForm.note" :placeholder="lang === 'zh' ? '早上散步半小时' : 'walked 30 minutes in the morning'" />
            </div>
            <div class="small danger-text mb-8" v-if="checkinError">{{ checkinError }}</div>
            <button class="btn primary big" @click="submitCheckin" :disabled="checkinBusy">{{ checkinBusy ? t('recording') : t('submitCheckin') }}</button>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('advice') }}</div>
            <div class="empty" v-if="!checkinResult"><div class="small">{{ t('noCheckin') }}</div></div>
            <div v-else>
              <div class="row wrap mb-8">
                <span class="chip" :class="checkinResult.bp.color">{{ localText(checkinResult.bp.en, checkinResult.bp.zh) }}</span>
                <span class="chip" :class="checkinResult.sleep.color">{{ localText(checkinResult.sleep.en, checkinResult.sleep.zh) }}</span>
                <span class="chip">{{ t('sentiment') }} {{ fmtSent(checkinResult.mood_sentiment.score) }}</span>
              </div>
              <div class="advice-item" v-for="(a, i) in (lang === 'zh' ? checkinResult.advice_zh : checkinResult.advice_en)" :key="i">
                <span class="chip accent">{{ i + 1 }}</span><span>{{ a }}</span>
              </div>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('trendBP') }}</div>
              <div v-html="bpChart" v-if="trend.systolic && trend.systolic.length"></div>
              <div class="empty" v-else><div class="small">{{ t('noCheckin') }}</div></div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('trendSleep') }}</div>
              <div v-html="sleepChart" v-if="trend.sleep && trend.sleep.length"></div>
              <div class="empty" v-else><div class="small">{{ t('noCheckin') }}</div></div>
            </div>
          </div>
        </div>
        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('recent') }}</div>
          <div class="empty" v-if="!checkinItems.length"><div class="small">{{ t('noCheckin') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('systolic') }} / {{ t('diastolic') }}</th><th>{{ t('sleepHours') }}</th><th>{{ t('mood') }}</th><th>{{ t('noteLabel') }}</th></tr></thead>
            <tbody>
              <tr v-for="(c, i) in checkinItems" :key="i">
                <td class="small faint nowrap">{{ UI.fmtDate(c.created_at) }}</td>
                <td>{{ c.systolic }} / {{ c.diastolic }}</td>
                <td>{{ c.sleep_hours }} h</td>
                <td>{{ moodLabel(c.mood) }}</td>
                <td class="small muted">{{ c.note }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 家属视图 ================= -->
      <section v-if="page === 'family'" class="fade-in">
        <div class="page-head"><h2>{{ t('familyTitle') }}</h2><p>{{ t('familySub') }}</p></div>
        <div class="empty" v-if="!family"><div class="small">{{ t('pleaseWait') }}</div></div>
        <div v-else>
          <div class="card mb-16">
            <div class="between">
              <div>
                <div class="card-title">{{ localText(family.resident.name_en, family.resident.name_zh) }}</div>
                <div class="small faint">{{ t('age') }} {{ family.resident.age }} · {{ t('room') }} {{ family.resident.room }} · {{ localText(family.resident.community_en, family.resident.community_zh) }}</div>
              </div>
              <div class="tag-list">
                <span class="chip" v-for="(c, i) in (lang === 'zh' ? family.resident.conditions_zh : family.resident.conditions_en)" :key="i">{{ c }}</span>
              </div>
            </div>
            <div class="divider"></div>
            <div class="contact-row" v-for="(c, i) in family.contacts" :key="i">
              <div><b>{{ localText(c.name_en, c.name_zh) }}</b> · {{ localText(c.relation_en, c.relation_zh) }}</div>
              <span class="mono small">{{ c.phone }}</span>
            </div>
          </div>
          <div class="grid cols-2">
            <div class="card">
              <div class="card-title mb-8">{{ t('recentCheckins') }}</div>
              <div class="empty" v-if="!family.checkins.length"><div class="small">{{ t('noData') }}</div></div>
              <div v-else>
                <div class="family-item" v-for="(c, i) in family.checkins" :key="i">
                  <span class="ts">{{ UI.fmtDate(c.created_at) }}</span>
                  <span>{{ c.systolic }}/{{ c.diastolic }} · {{ c.sleep_hours }}h · {{ moodLabel(c.mood) }}</span>
                </div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('recentChats') }}</div>
              <div class="empty" v-if="!family.chats.length"><div class="small">{{ t('noData') }}</div></div>
              <div v-else>
                <div class="family-item" v-for="(c, i) in family.chats" :key="i">
                  <span class="ts">{{ UI.fmtDate(c.at) }}</span>
                  <span>{{ c.message }}</span>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('sosHistory') }}</div>
              <div class="empty" v-if="!family.sos.length"><div class="small">{{ t('noSOS') }}</div></div>
              <div v-else>
                <div class="family-item" v-for="(s, i) in family.sos" :key="i">
                  <span class="ts">{{ UI.fmtDate(s.at) }}</span>
                  <span class="danger-text">{{ s.reason || t('sosTitle') }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史记录 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="empty" v-if="!family"><div class="small">{{ t('pleaseWait') }}</div></div>
        <div class="card" v-else>
          <div class="card-title mb-8">{{ localText(family.resident.name_en, family.resident.name_zh) }}</div>
          <div class="empty" v-if="!timeline.length"><div class="big">◷</div><div class="small">{{ t('noData') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('action') }}</th><th>{{ t('detail') }}</th></tr></thead>
            <tbody>
              <tr v-for="row in timeline" :key="row.key">
                <td class="small faint nowrap">{{ UI.fmtDate(row.at) }}</td>
                <td>
                  <span class="chip" :class="row.kind === 'sos' ? 'danger' : (row.kind === 'checkin' ? 'ok' : 'accent')">
                    {{ row.kind === 'sos' ? t('navSOS') : (row.kind === 'checkin' ? t('navCheckin') : t('navChat')) }}
                  </span>
                </td>
                <td>{{ row.text }} <span class="tiny faint">{{ row.meta }}</span></td>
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
            <div class="between mb-16">
              <span class="small muted">{{ t('voice') }}</span>
              <div class="seg"><button :class="{ on: voiceOn }" @click="!voiceOn && toggleVoice()">ON</button><button :class="{ on: !voiceOn }" @click="voiceOn && toggleVoice()">OFF</button></div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n" :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '20px' }">★</button>
            </div>
            <textarea class="textarea" v-model="feedback.comment" :placeholder="t('comment')"></textarea>
            <button class="btn mt-12" @click="submitFeedback">{{ t('submitFeedback') }}</button>
          </div>
        </div>
        <div class="card mt-16">
          <div class="card-title mb-8">{{ t('methodTitle') }}</div>
          <div class="tag-list">
            <span class="chip accent" v-for="(m, i) in meta.methods" :key="i">{{ localText(m.en, m.zh) }}</span>
          </div>
          <div class="divider"></div>
          <div class="small faint">{{ t('about') }}: {{ localText(meta.name_en, meta.name_zh) }} · v{{ meta.version }} · {{ t('offline') }} · {{ t('port') }} {{ meta.port }}</div>
        </div>
      </section>

      <!-- ================= 管理：居民 ================= -->
      <section v-if="page === 'residents' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('residentsTitle') }}</h2><p>{{ t('residentsSub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ residents.length }} {{ t('navResidents') }}</div>
            <button class="btn primary sm" @click="addResident">{{ t('addResident') }}</button>
          </div>
          <table class="table">
            <thead><tr><th>{{ t('residentName') }}</th><th>{{ t('residentAge') }}</th><th>{{ t('residentRoom') }}</th><th>{{ t('residentPhone') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="r in residents" :key="r.id">
                <td><div class="bold">{{ r.name_zh }}</div><div class="tiny faint">{{ r.name_en }}</div></td>
                <td>{{ r.age }}</td>
                <td>{{ r.room }}</td>
                <td class="mono small">{{ (r.contacts && r.contacts[0] && r.contacts[0].phone) || '-' }}</td>
                <td class="right"><div class="row" style="justify-content:flex-end">
                  <button class="btn sm ghost" @click="editResident(r)">{{ t('edit') }}</button>
                  <button class="btn sm danger" @click="deleteResident(r)">{{ t('delete') }}</button>
                </div></td>
              </tr>
              <tr v-if="!residents.length"><td colspan="5" class="center faint" style="padding:28px">{{ t('noData') }}</td></tr>
            </tbody>
          </table>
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
                <td><div class="row"><div class="user-avatar">{{ initials(u.display_name) }}</div><div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div></div></td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right"><div class="row" style="justify-content:flex-end">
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

<!-- ================= 到点用药提醒（全局，最高层） ================= -->
<div class="reminder-mask" v-if="reminder">
  <div class="reminder-box">
    <h3>{{ t('reminderTitle') }}</h3>
    <div class="drug">{{ reminder.med.name }} · {{ reminder.med.dose }}</div>
    <p class="muted">{{ reminder.time }} · {{ t('reminderBody') }}</p>
    <div class="row" style="justify-content:center;gap:12px">
      <button class="btn primary big" @click="closeReminder(true)">{{ t('reminderOk') }}</button>
      <button class="btn big ghost" @click="snoozeReminder">{{ t('reminderLater') }}</button>
    </div>
  </div>
</div>
`,
    });                                                                            // 应用配置结束

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
